package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;

import static org.assertj.core.api.Assertions.assertThat;

class AccountRecoveryTest extends ApiTestSupport {
    private static final String ISSUE = "/api/auth/recovery-code";
    private static final String REDEEM = "/api/auth/recover";
    private static final String NEXT = "  NewPassword 🌿 2027  ";

    @Autowired AccountRecovery recovery;
    @Autowired AuthAttempts attempts;

    private String issue(String token) throws Exception {
        var result = ok(postReq(ISSUE, token, "{\"currentPassword\":\"123456\"}"));
        assertThat(result.path("expiresAt").asText()).isNotEmpty();
        String code = result.path("code").asText();
        assertThat(code).matches("[0-9A-F]{4}(-[0-9A-F]{4}){7}");
        return code;
    }

    private String redeem(String login, String code) throws Exception {
        return om.writeValueAsString(Map.of("loginName", login, "code", code, "newPassword", NEXT));
    }

    @ParameterizedTest
    @ValueSource(strings = {TEACHER, STUDENT, "admin01"})
    void recoveryWorksOncePerRoleAndRevokesAllSessions(String loginName) throws Exception {
        String first = login(loginName), another = login(loginName), unrelated = teacher2Token();
        String firstCode = issue(first);
        String code = issue(another);
        assertThat(code).isNotEqualTo(firstCode);
        assertThat(jdbc.queryForObject("SELECT code_hash FROM account_recovery", String.class))
                .matches("[a-f0-9]{64}").doesNotContain(code, code.replace("-", ""));
        assertThat(ok(getReq("/api/auth/sessions", first)).toString()).doesNotContain(code);
        assertThat(expect(400, postReq(REDEEM, null, redeem(loginName, firstCode))).path("error").asText())
                .isEqualTo("RECOVERY_INVALID");
        ok(getReq("/api/me", first));
        String body = redeem(loginName, code.toLowerCase(java.util.Locale.ROOT).replace("-", ""));
        assertThat(ok(postReq(REDEEM, null, body)).path("reauthenticate").asBoolean()).isTrue();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
        expect(400, postReq(REDEEM, null, body));
        expect(401, getReq("/api/me", first));
        expect(401, getReq("/api/me", another));
        ok(getReq("/api/me", unrelated));
        expect(401, postReq("/api/auth/login", null,
                om.writeValueAsString(Map.of("loginName", loginName, "password", "123456"))));
        ok(postReq("/api/auth/login", null, om.writeValueAsString(Map.of("loginName", loginName, "password", NEXT))));
    }

    @Test void invalidInputsCannotDiscloseOrReplaceCredentials() throws Exception {
        expect(401, postReq(ISSUE, null, "{}"));
        String token = teacherToken();
        String code = issue(token);
        expect(403, postReq(ISSUE, token, "{\"currentPassword\":\"wrong\"}"));
        var missing = expect(400, postReq(REDEEM, null, redeem("unknown", code)));
        var mismatch = expect(400, postReq(REDEEM, null, redeem(STUDENT, code)));
        assertThat(missing).isEqualTo(mismatch);
        assertThat(missing.toString()).doesNotContain("unknown", code, NEXT);
        expect(400, postReq(REDEEM, null, redeem(TEACHER, code).replace(NEXT, "short")));
        ok(putReq("/api/auth/password", token, om.writeValueAsString(
                Map.of("currentPassword", "123456", "newPassword", NEXT))));
        expect(400, postReq(REDEEM, null, redeem(TEACHER, code)));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
    }

    @Test void suspendedAccountAndExpiredCodesFailClosed() throws Exception {
        String code = issue(teacherToken());
        jdbc.update("INSERT INTO campus_hold(teacher_id,disabled_at) VALUES('t_01',CURRENT_TIMESTAMP)");
        expect(400, postReq(REDEEM, null, redeem(TEACHER, code)));
        jdbc.update("DELETE FROM campus_hold WHERE teacher_id='t_01'");
        jdbc.update("UPDATE account_recovery SET expires_at=0");
        expect(400, postReq(REDEEM, null, redeem(TEACHER, code)));
        recovery.cleanup();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
    }

    @Test void recreatedStudentCannotInheritDeletedCredentials() throws Exception {
        String teacher = teacherToken();
        String body = "{\"sno\":\"2026999901\",\"name\":\"安全验证\",\"classId\":\"cls_01\"}";
        var created = expect(201, postReq("/api/student-accounts", teacher, body));
        String login = created.at("/account/loginName").asText();
        String token = login(login);
        String code = issue(token);
        ok(deleteReq("/api/students/" + created.path("studentId").asText(), teacher));
        expect(201, postReq("/api/student-accounts", teacher, body));
        expect(401, getReq("/api/me", token));
        expect(400, postReq(REDEEM, null, redeem(login, code)));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
    }

    @Test void limitsAreIndependentPerAccountAndActionAndExpire() throws Exception {
        for (int i = 0; i < 5; i++) {
            expect(401, postReq("/api/auth/login", null, "{\"loginName\":\" Teacher01 \",\"password\":\"incorrect\"}"));
            expect(400, postReq(REDEEM, null, redeem(TEACHER, "not-a-code")));
        }
        var denied = postReq("/api/auth/login", null, "{\"loginName\":\"teacher01\",\"password\":\"123456\"}");
        var retry = expect(429, denied);
        assertThat(retry.path("error").asText()).isEqualTo("RATE_LIMITED");
        assertThat(retry.path("retryAfterSeconds").asInt()).isBetween(1, 300);
        assertThat(denied.andReturn().getResponse().getHeader("Retry-After")).isEqualTo(retry.path("retryAfterSeconds").asText());
        expect(429, postReq(REDEEM, null, redeem(TEACHER, "not-a-code")));
        ok(getReq("/api/me", teacher2Token()));
        jdbc.update("UPDATE auth_attempt SET expires_at=0");
        ok(getReq("/api/me", teacherToken()));
        attempts.cleanup();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM auth_attempt WHERE expires_at=0", Integer.class)).isZero();
    }

    @Test void successfulRecoveryLetsALockedOutUserLogInWithTheirNewPassword() throws Exception {
        String code = issue(teacherToken());
        String wrong = "{\"loginName\":\"teacher01\",\"password\":\"incorrect\"}";
        for (int i = 0; i < 5; i++) expect(401, postReq("/api/auth/login", null, wrong));
        expect(429, postReq("/api/auth/login", null, wrong));
        ok(postReq(REDEEM, null, redeem(TEACHER, code)));
        ok(postReq("/api/auth/login", null, om.writeValueAsString(Map.of("loginName", TEACHER, "password", NEXT))));
    }

    @Test void oneAddressCannotCycleUnlimitedRecoveryNames() throws Exception {
        for (int i = 0; i < 30; i++) expect(400, postReq(REDEEM, null, redeem("missing-" + i, "invalid")));
        expect(429, postReq(REDEEM, null, redeem(STUDENT, "invalid")));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM auth_attempt", Integer.class)).isEqualTo(31);
    }
}
