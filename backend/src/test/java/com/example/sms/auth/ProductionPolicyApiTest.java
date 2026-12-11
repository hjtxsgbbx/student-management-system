package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;

import static org.assertj.core.api.Assertions.assertThat;

/** Production auth flags over an isolated H2 fixture, without changing demo policy. */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:production_policy;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1",
        "app.auth.demo-mode=false", "app.auth.self-registration-enabled=false",
        "app.auth.min-password-length=6"
})
class ProductionPolicyApiTest extends ApiTestSupport {
    @Test void optionsCannotWeakenTheSharedPasswordPolicy() throws Exception {
        JsonNode policy = ok(getReq("/api/auth/options", null));
        assertThat(policy.get("demoMode").asBoolean()).isFalse();
        assertThat(policy.get("selfRegistrationEnabled").asBoolean()).isFalse();
        assertThat(policy.get("minPasswordLength").asInt()).isEqualTo(15);
        assertThat(policy.get("maxPasswordLength").asInt()).isEqualTo(128);
    }

    @Test void disabledRegistrationCannotBeBypassedWithDirectPost() throws Exception {
        expect(404, postReq("/api/auth/register", null, om.writeValueAsString(
                Map.of("sno", "2026010408", "name", "龚悦", "password", "ProductionPassphrase-1"))));
        assertThat(jdbc.queryForObject("SELECT login_name FROM student WHERE sno='2026010408'", String.class)).isNull();
    }

    @Test void generatedInitialCredentialsAreUniqueAndShownOnlyOnCreation() throws Exception {
        String token = teacherToken();
        String previous = null;
        for (int i = 0; i < 2; i++) {
            String sno = "202698880" + i;
            JsonNode body = expect(201, postReq("/api/student-accounts", token, om.writeValueAsString(
                    Map.of("sno", sno, "name", "生产账号验证", "classId", "cls_01"))));
            JsonNode account = body.get("account");
            String initial = account.get("initialPassword").asText();
            assertThat(initial).hasSize(24).matches("[A-Za-z0-9_-]+")
                    .isNotEqualTo("123456").isNotEqualTo(previous);
            assertThat(account.get("showOnce").asBoolean()).isTrue();
            assertThat(jdbc.queryForObject("SELECT password FROM student WHERE sno=?", String.class, sno))
                    .startsWith("$argon2id$").doesNotContain(initial);
            ok(postReq("/api/auth/login", null, om.writeValueAsString(
                    Map.of("loginName", account.get("loginName").asText(), "password", initial))));
            String directory = ok(getReq("/api/classes/cls_01/students?q=" + sno, token)).toString();
            assertThat(directory).doesNotContain(initial, "initialPassword", "password");
            previous = initial;
        }
    }
}
