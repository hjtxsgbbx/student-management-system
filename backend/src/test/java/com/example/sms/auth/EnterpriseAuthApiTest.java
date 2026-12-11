package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import com.example.sms.common.ApiException;
import com.example.sms.common.Role;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import org.springframework.http.MediaType;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

class EnterpriseAuthApiTest extends ApiTestSupport {
    private static final String NEW_PASSWORD = "correct horse 学序 2026";

    @Test void seedsStoreArgon2InsteadOfPlaintext() throws Exception {
        assertThat(jdbc.queryForObject("SELECT password FROM teacher WHERE teacher_id='t_01'", String.class))
                .startsWith("$argon2id$v=19$m=19456,t=2,p=1$");
        assertThat(jdbc.queryForObject("SELECT password FROM student WHERE student_id='stu_0101'", String.class))
                .startsWith("$argon2id$");
        ok(getReq("/api/me", teacherToken()));
        ok(getReq("/api/me", studentToken()));
    }

    @Test void plaintextCredentialsAreNeverAccepted() throws Exception {
        jdbc.update("UPDATE teacher SET password='123456' WHERE teacher_id='t_02'");
        expect(401, postReq("/api/auth/login", null,
                "{\"loginName\":\"teacher02\",\"password\":\"123456\"}"));
    }

    @Test void sessionStoresOnlyDigestAndPublicMetadata() throws Exception {
        String token = teacherToken();
        assertThat(token).matches("[A-Za-z0-9_-]{43}");
        JsonNode body = ok(getReq("/api/auth/sessions", token));
        assertThat(body.get("items")).hasSize(1);
        assertThat(body.get("items").get(0).get("current").asBoolean()).isTrue();
        String digest = jdbc.queryForObject("SELECT token_hash FROM auth_session WHERE user_id='t_01'", String.class);
        assertThat(digest).matches("[0-9a-f]{64}").doesNotContain(token);
        assertThat(body.toString()).doesNotContain(token, digest);
        assertThat(body.get("idleTimeoutMinutes").asInt()).isEqualTo(120);
        assertThat(body.get("absoluteTimeoutMinutes").asInt()).isEqualTo(720);
    }

    @Test void revokeOthersKeepsCallingSessionAndOtherAccounts() throws Exception {
        String one = teacherToken(), two = teacherToken(), other = teacher2Token();
        assertThat(ok(postReq("/api/auth/sessions/revoke-others", two, "{}"))
                .get("revokedCount").asInt()).isEqualTo(1);
        expect(401, getReq("/api/me", one));
        ok(getReq("/api/me", two));
        ok(getReq("/api/me", other));
    }

    @Test void individualRevokeChecksOwnershipAndCurrentSession() throws Exception {
        String mine = teacherToken(), theirs = teacher2Token();
        String target = ok(getReq("/api/auth/sessions", theirs)).get("items").get(0).get("sessionId").asText();
        expect(404, deleteReq("/api/auth/sessions/" + target, mine));
        ok(getReq("/api/me", theirs));
        String own = ok(getReq("/api/auth/sessions", mine)).get("items").get(0).get("sessionId").asText();
        assertThat(ok(deleteReq("/api/auth/sessions/" + own, mine)).get("current").asBoolean()).isTrue();
        expect(401, getReq("/api/me", mine));
    }

    @Test void idleAndAbsoluteExpiryAreBothEnforced() throws Exception {
        String idle = teacherToken();
        jdbc.update("UPDATE auth_session SET expires_at=? WHERE user_id='t_01'", System.currentTimeMillis() - 60000);
        expect(401, getReq("/api/me", idle));
        String absolute = teacherToken();
        jdbc.update("UPDATE auth_session SET absolute_expires_at=? WHERE user_id='t_01'", System.currentTimeMillis() - 60000);
        expect(401, getReq("/api/me", absolute));
    }

    @Test void accountDeletionInvalidatesSessions() throws Exception {
        String token = teacherToken();
        jdbc.update("DELETE FROM teacher WHERE teacher_id='t_01'");
        expect(401, getReq("/api/me", token));
    }

    @Test void changeRequiresCurrentPasswordAndStrongNewPassword() throws Exception {
        String token = teacherToken();
        expect(403, putReq("/api/auth/password", token, passwordBody("wrong", NEW_PASSWORD)));
        expect(400, putReq("/api/auth/password", token, passwordBody("123456", "too short")));
        expect(400, putReq("/api/auth/password", token, passwordBody("123456", "x".repeat(129))));
        ok(getReq("/api/me", token));
    }

    @Test void changeRevokesEverySessionAndOldPassword() throws Exception {
        String one = teacherToken(), two = teacherToken();
        assertThat(ok(putReq("/api/auth/password", one, passwordBody("123456", NEW_PASSWORD)))
                .get("reauthenticate").asBoolean()).isTrue();
        expect(401, getReq("/api/me", one));
        expect(401, getReq("/api/me", two));
        expect(401, loginWith("teacher01", "123456"));
        JsonNode fresh = ok(loginWith("teacher01", NEW_PASSWORD));
        ok(getReq("/api/me", fresh.get("token").asText()));
        assertThat(jdbc.queryForObject("SELECT password FROM teacher WHERE teacher_id='t_01'", String.class))
                .startsWith("$argon2id$").doesNotContain(NEW_PASSWORD);
    }

    @Test void studentCanChangeOnlyOwnPassword() throws Exception {
        String student = studentToken(), teacher = teacherToken();
        ok(putReq("/api/auth/password", student, passwordBody("123456", NEW_PASSWORD)));
        expect(401, getReq("/api/me", student));
        ok(getReq("/api/me", teacher));
        ok(loginWith(STUDENT, NEW_PASSWORD));
    }

    @Test void registrationHashesCredential() throws Exception {
        JsonNode body = ok(postReq("/api/auth/register", null,
                om.writeValueAsString(Map.of("sno","2026010408","name","龚悦","password",NEW_PASSWORD))));
        ok(getReq("/api/me", body.get("token").asText()));
        assertThat(jdbc.queryForObject("SELECT password FROM student WHERE sno='2026010408'", String.class))
                .startsWith("$argon2id$").doesNotContain(NEW_PASSWORD);
    }

    @Test void creationHashesOnceShownDemoCredential() throws Exception {
        JsonNode result = expect(201, postReq("/api/student-accounts", teacherToken(),
                "{\"sno\":\"2026999901\",\"name\":\"安全验证\",\"classId\":\"cls_01\"}"));
        assertThat(result.get("account").get("initialPassword").asText()).isEqualTo("123456");
        assertThat(jdbc.queryForObject("SELECT password FROM student WHERE sno='2026999901'", String.class))
                .startsWith("$argon2id$");
    }

    @Test void publicOptionsExposeOnlyPolicy() throws Exception {
        JsonNode body = ok(getReq("/api/auth/options", null));
        assertThat(body.get("demoMode").asBoolean()).isTrue();
        assertThat(body.get("minPasswordLength").asInt()).isEqualTo(15);
        assertThat(body.get("maxPasswordLength").asInt()).isEqualTo(128);
        assertThat(body.size()).isEqualTo(4);
    }

    @Test void unicodePasswordLimitsCountCodePointsAndPreserveSpaces() throws Exception {
        String token = teacherToken();
        String emoji = "\uD83D\uDD10";
        expect(400, putReq("/api/auth/password", token, passwordBody("123456", emoji.repeat(14))));
        String next = " " + emoji.repeat(126) + " ";
        ok(putReq("/api/auth/password", token, passwordBody("123456", next)));
        expect(401, loginWith("teacher01", next.strip()));
        String fresh = ok(loginWith("teacher01", next)).get("token").asText();
        String spaces = " ".repeat(15);
        ok(putReq("/api/auth/password", fresh, passwordBody(next, spaces)));
        ok(loginWith("teacher01", spaces));
    }

    @Autowired AuthService authService;

    @Test void revokedInFlightCallerCannotRevokeSessionsFromANewLogin() throws Exception {
        String first = teacherToken();
        String changer = teacherToken();
        CurrentUser captured = new CurrentUser("t_01", TEACHER, "李明", Role.TEACHER, null);
        ok(putReq("/api/auth/password", changer, passwordBody("123456", NEW_PASSWORD)));
        String fresh = ok(loginWith(TEACHER, NEW_PASSWORD)).get("token").asText();
        assertThatThrownBy(() -> authService.revokeOtherSessions(captured, first))
                .isInstanceOfSatisfying(ApiException.class, ex -> assertThat(ex.getStatus().value()).isEqualTo(401));
        ok(getReq("/api/me", fresh));
        String target = ok(getReq("/api/auth/sessions", fresh)).get("items").get(0).get("sessionId").asText();
        assertThatThrownBy(() -> authService.revokeSession(captured, target, first))
                .isInstanceOfSatisfying(ApiException.class, ex -> assertThat(ex.getStatus().value()).isEqualTo(401));
        ok(getReq("/api/me", fresh));
    }

    private String passwordBody(String current, String next) throws Exception {
        return om.writeValueAsString(Map.of("currentPassword", current, "newPassword", next));
    }
    private org.springframework.test.web.servlet.ResultActions loginWith(String login, String password) throws Exception {
        return mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                .content(om.writeValueAsString(Map.of("loginName",login,"password",password))));
    }
}
