package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.time.Instant;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import static org.assertj.core.api.Assertions.assertThat;

class AssistedRecoveryTest extends ApiTestSupport {
    private static final String ISSUE = "/api/auth/assisted-recovery";
    private static final String REDEEM = "/api/auth/recover";
    private static final String NEXT = "replacement password 2027";
    private static final String STUDENT_REQUEST = """
            {"targetRole":"STUDENT","targetId":"stu_0101","identifier":"2026010101",
             "identityVerified":true,"currentPassword":"123456"}
            """;

    private String request(String role, String id, String identifier) throws Exception {
        return om.writeValueAsString(Map.of("targetRole", role, "targetId", id, "identifier", identifier,
                "identityVerified", true, "currentPassword", "123456"));
    }

    private JsonNode issue(String operator, String body) throws Exception {
        Instant before = Instant.now();
        var actions = postReq(ISSUE, operator, body);
        var response = ok(actions);
        assertThat(actions.andReturn().getResponse().getHeader("Cache-Control")).isEqualTo("no-store");
        assertThat(Instant.parse(response.path("expiresAt").asText()))
                .isBetween(before.plusSeconds(899), Instant.now().plusSeconds(900));
        assertThat(response.path("code").asText()).matches("[0-9A-F]{4}(-[0-9A-F]{4}){7}");
        return response;
    }

    private String redeem(String login, String code) throws Exception {
        return om.writeValueAsString(Map.of("loginName", login, "code", code, "newPassword", NEXT));
    }

    @ParameterizedTest
    @CsvSource({"STUDENT,stu_0101,2026010101,s2026010101", "TEACHER,t_01,teacher01,teacher01"})
    void auditedResetIsSingleUseAndOnlyEndsTargetSessions(String role, String id, String identifier,
                                                          String loginName) throws Exception {
        String admin = login("admin01"), first = login(loginName), second = login(loginName);
        String previous = ok(postReq("/api/auth/recovery-code", first, "{\"currentPassword\":\"123456\"}"))
                .path("code").asText();
        var receipt = issue(admin, request(role, id, identifier));
        String code = receipt.path("code").asText();
        assertThat(receipt.path("loginName").asText()).isEqualTo(loginName);
        String hash = jdbc.queryForObject("SELECT code_hash FROM account_recovery", String.class);
        assertThat(hash).matches("[a-f0-9]{64}").doesNotContain(code.replace("-", "").toLowerCase());
        expect(400, postReq(REDEEM, null, redeem(loginName, previous)));
        expect(400, postReq(REDEEM, null, redeem(TEACHER2, code)));
        ok(getReq("/api/me", first));
        String body = redeem(loginName, code);
        assertThat(ok(postReq(REDEEM, null, body)).path("reauthenticate").asBoolean()).isTrue();
        assertThat(expect(400, postReq(REDEEM, null, body)).path("error").asText()).isEqualTo("RECOVERY_INVALID");
        expect(401, getReq("/api/me", first));
        expect(401, getReq("/api/me", second));
        ok(getReq("/api/me", admin));
        ok(postReq("/api/auth/login", null, om.writeValueAsString(Map.of("loginName", loginName, "password", NEXT))));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();

        var issued = jdbc.queryForMap("SELECT * FROM campus_log WHERE action_name='签发临时恢复码'");
        var completed = jdbc.queryForMap("SELECT * FROM campus_log WHERE action_name='临时恢复码重设口令'");
        assertThat(issued.get("actor").toString()).contains("adm_01");
        assertThat(issued.get("details").toString()).contains("当面核验", role, id);
        assertThat(issued.get("created_at")).isNotNull();
        assertThat(completed.get("actor").toString()).contains(id);
        assertThat(completed.get("details").toString()).contains("adm_01", issued.get("event_id").toString());
        assertThat(completed.get("created_at")).isNotNull();
        assertThat(issued.toString() + completed).doesNotContain(code, hash, NEXT);
    }

    @Test void requiresAdminAttestationAndCurrentPassword() throws Exception {
        String admin = login("admin01");
        expect(401, postReq(ISSUE, null, STUDENT_REQUEST));
        expect(403, postReq(ISSUE, teacherToken(), STUDENT_REQUEST));
        expect(403, postReq(ISSUE, studentToken(), STUDENT_REQUEST));
        expect(403, postReq(ISSUE, admin, request("ADMIN", "adm_01", "admin01")));
        expect(400, postReq(ISSUE, admin, STUDENT_REQUEST.replace("true", "false")));
        var denied = expect(403, postReq(ISSUE, admin, STUDENT_REQUEST.replace("123456", "bad-password")));
        assertThat(denied.path("error").asText()).isEqualTo("CURRENT_PASSWORD_INVALID");
        assertThat(denied.toString()).doesNotContain("bad-password");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log", Integer.class)).isZero();
    }

    @Test void staffReauthenticationCannotBypassTheSharedPasswordLimit() throws Exception {
        String admin = login("admin01");
        for (int i = 0; i < 5; i++) {
            expect(403, postReq(ISSUE, admin, STUDENT_REQUEST.replace("123456", "bad-password")));
        }
        expect(429, postReq(ISSUE, admin, STUDENT_REQUEST));
        expect(429, postReq("/api/auth/recovery-code", admin, "{\"currentPassword\":\"123456\"}"));
    }

    @Test void blocksStaleRosterMismatchesSuspendedTeachersAndUnregisteredStudents() throws Exception {
        String admin = login("admin01");
        expect(409, postReq(ISSUE, admin, request("STUDENT", "stu_0101", "2026010102")));
        expect(409, postReq(ISSUE, admin, request("STUDENT", "stu_0408", "2026010408")));
        expect(409, postReq(ISSUE, admin, request("STUDENT", "deleted", "2026010101")));
        jdbc.update("INSERT INTO campus_hold(teacher_id,disabled_at) VALUES('t_01',CURRENT_TIMESTAMP)");
        expect(409, postReq(ISSUE, admin, request("TEACHER", "t_01", TEACHER)));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
    }

    @Test void expiredAndReplacedCodesCannotResetAnAccountOrEndItsSessions() throws Exception {
        String admin = login("admin01"), student = studentToken();
        String original = issue(admin, STUDENT_REQUEST).path("code").asText();
        String replacement = issue(admin, STUDENT_REQUEST).path("code").asText();
        expect(400, postReq(REDEEM, null, redeem(STUDENT, original)));
        jdbc.update("UPDATE account_recovery SET expires_at=0");
        expect(400, postReq(REDEEM, null, redeem(STUDENT, replacement)));
        ok(getReq("/api/me", student));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log WHERE action_name='临时恢复码重设口令'",
                Integer.class)).isZero();
    }
}
