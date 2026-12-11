package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.example.sms.auth.dto.ChangePasswordRequest;
import com.example.sms.common.Role;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** Real transactions and separate connections; inherited per-test rollback is deliberately disabled. */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:auth_concurrency;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"
})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AuthConcurrencyTest extends ApiTestSupport {
    @Autowired AuthService auth;
    @Autowired PlatformTransactionManager transactions;

    @Test void teacherOldCredentialCannotIssueSessionAcrossPasswordCommit() throws Exception {
        assertPasswordChangeSerializesLogin("teacher", "teacher_id", "t_01", TEACHER, Role.TEACHER);
    }

    @Test void studentOldCredentialCannotIssueSessionAcrossPasswordCommit() throws Exception {
        assertPasswordChangeSerializesLogin("student", "student_id", "stu_0101", STUDENT, Role.STUDENT);
    }

    private void assertPasswordChangeSerializesLogin(String table, String key, String id,
                                                      String login, Role role) throws Exception {
        String original = jdbc.queryForObject("SELECT password FROM " + table + " WHERE " + key + "=?", String.class, id);
        String token = login(login);
        String next = "ConcurrentPassphrase-2026";
        var executor = Executors.newSingleThreadExecutor();
        CountDownLatch started = new CountDownLatch(1);
        try {
            Future<?> attempt = new TransactionTemplate(transactions).execute(tx -> {
                // Hold precisely the account row used by login before starting the competing request.
                jdbc.queryForObject("SELECT password FROM " + table + " WHERE " + key + "=? FOR UPDATE", String.class, id);
                auth.changePassword(new CurrentUser(id, login, "test", role, null),
                        new ChangePasswordRequest("123456", next), token);
                Future<?> future = executor.submit(() -> {
                    started.countDown();
                    try {
                        return mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders
                                .post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                                .content(om.writeValueAsString(Map.of("loginName", login, "password", "123456"))))
                                .andReturn().getResponse().getStatus();
                    } catch (Exception ex) { throw new IllegalStateException(ex); }
                });
                try {
                    assertThat(started.await(5, TimeUnit.SECONDS)).isTrue();
                    assertThatThrownBy(() -> future.get(200, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(ex);
                }
                return future;
            });
            assertThat(attempt.get(8, TimeUnit.SECONDS)).isEqualTo(401);
            expect(401, getReq("/api/me", token));
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM auth_session WHERE user_id=? AND role=?",
                    Integer.class, id, role.name())).isZero();
            ok(postReq("/api/auth/login", null, om.writeValueAsString(Map.of("loginName", login, "password", next))));
        } finally {
            executor.shutdownNow();
            assertThat(executor.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
            jdbc.update("UPDATE " + table + " SET password=? WHERE " + key + "=?", original, id);
            jdbc.update("DELETE FROM auth_session");
        }
    }
}
