package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.example.sms.auth.dto.ChangePasswordRequest;
import com.example.sms.common.ApiException;
import com.example.sms.common.Role;
import java.util.Map;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** Real transactions and separate connections; inherited per-test rollback is deliberately disabled. */
@SpringBootTest(properties = {
        "app.auth.login-concurrency=2", "app.auth.login-wait-millis=3000",
        "spring.datasource.url=jdbc:h2:mem:auth_concurrency;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"
})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class AuthConcurrencyTest extends ApiTestSupport {
    @Autowired AuthService auth;
    @Autowired AuthAttempts attempts;
    @Autowired PlatformTransactionManager transactions;

    @Test void saturatedLoginQueueDoesNotConsumeFailureBudgetAndRecoversWhenSlotsFree() throws Exception {
        var executor = Executors.newFixedThreadPool(2);
        var entered = new CountDownLatch(2);
        var release = new CountDownLatch(1);
        List<Future<Boolean>> running = new ArrayList<>();
        try {
            for (int i = 0; i < 2; i++) {
                String name = "in-flight-" + i;
                running.add(executor.submit(() -> attempts.check("login", name, new MockHttpServletRequest(),
                        new MockHttpServletResponse(), () -> {
                            entered.countDown();
                            try {
                                return release.await(8, TimeUnit.SECONDS);
                            } catch (InterruptedException e) {
                                Thread.currentThread().interrupt();
                                throw new AssertionError(e);
                            }
                        })));
            }
            assertThat(entered.await(5, TimeUnit.SECONDS)).isTrue();
            var request = new MockHttpServletRequest();
            request.setRemoteAddr("192.0.2.25");
            var response = new MockHttpServletResponse();
            assertThatThrownBy(() -> attempts.check("login", "queued", request, response, () -> true))
                    .isInstanceOfSatisfying(ApiException.class, e -> {
                        assertThat(e.getStatus().value()).isEqualTo(503);
                        assertThat(e.getError()).isEqualTo("LOGIN_BUSY");
                    });
            assertThat(response.getHeader("Retry-After")).isEqualTo("1");
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM auth_attempt WHERE bucket_hash IN (?,?)",
                    Integer.class, TokenStore.digest("login:address:192.0.2.25"), TokenStore.digest("login:login:queued")))
                    .isZero();
            release.countDown();
            for (var task : running) assertThat(task.get(5, TimeUnit.SECONDS)).isTrue();
            boolean accepted = attempts.check("login", "queued", request, new MockHttpServletResponse(), () -> true);
            assertThat(accepted).isTrue();
        } finally {
            release.countDown();
            executor.shutdownNow();
        }
    }

    @Test void successfulLoginsFromOneAddressWaitForCapacityInsteadOfExhaustingTheFailureLimit() throws Exception {
        var executor = Executors.newFixedThreadPool(32);
        var ready = new CountDownLatch(32);
        var release = new CountDownLatch(1);
        var logins = new ExecutorCompletionService<Boolean>(executor);
        try {
            for (int i = 0; i < 32; i++) {
                String name = "shared-network-" + i;
                logins.submit(() -> {
                    var request = new MockHttpServletRequest();
                    request.setRemoteAddr("192.0.2.19");
                    ready.countDown();
                    return attempts.check("login", name, request, new MockHttpServletResponse(), () -> {
                        try {
                            return release.await(5, TimeUnit.SECONDS);
                        } catch (InterruptedException e) {
                            Thread.currentThread().interrupt();
                            throw new AssertionError(e);
                        }
                    });
                });
            }
            assertThat(ready.await(5, TimeUnit.SECONDS)).isTrue();
            // Hold password checks open while the other requests arrive on the same network.
            assertThat(logins.poll(1, TimeUnit.SECONDS)).isNull();
            release.countDown();
            for (int i = 0; i < 32; i++) assertThat(logins.poll(5, TimeUnit.SECONDS).get()).isTrue();
            assertThat(jdbc.queryForObject("SELECT attempts FROM auth_attempt WHERE bucket_hash=?", Integer.class,
                    TokenStore.digest("login:address:192.0.2.19"))).isZero();
        } finally {
            release.countDown();
            executor.shutdownNow();
        }
    }

    @Test void successfulLoginsDoNotRefundOtherAccountsFailuresOrRaiseTheAddressLimit() {
        var request = new MockHttpServletRequest();
        request.setRemoteAddr("192.0.2.20");
        var response = new MockHttpServletResponse();
        for (int i = 0; i < 30; i++) {
            String name = "failed-" + i;
            if (i == 29) {
                boolean valid = attempts.check("login", "valid", request, response, () -> true);
                assertThat(valid).isTrue();
            }
            assertThatThrownBy(() -> attempts.check("login", name, request, response, () -> {
                throw new IllegalArgumentException("failed verification");
            })).isInstanceOf(IllegalArgumentException.class);
        }
        assertThatThrownBy(() -> attempts.check("login", "another", request, response, () -> true))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.getError()).isEqualTo("RATE_LIMITED"));
        assertThat(response.getHeader("Retry-After")).isNotBlank();
    }

    @Test void teacherOldCredentialCannotIssueSessionAcrossPasswordCommit() throws Exception {
        assertPasswordChangeSerializesLogin("teacher", "teacher_id", "t_01", TEACHER, Role.TEACHER);
    }

    @Test void studentOldCredentialCannotIssueSessionAcrossPasswordCommit() throws Exception {
        assertPasswordChangeSerializesLogin("student", "student_id", "stu_0101", STUDENT, Role.STUDENT);
    }

    @Test void twoConcurrentRequestsCannotRedeemOneCodeTwice() throws Exception {
        String original = jdbc.queryForObject("SELECT password FROM teacher WHERE teacher_id='t_02'", String.class);
        String token = teacher2Token();
        try {
            String code = ok(postReq("/api/auth/recovery-code", token, "{\"currentPassword\":\"123456\"}"))
                    .path("code").asText();
            String request = om.writeValueAsString(Map.of("loginName", TEACHER2, "code", code,
                    "newPassword", "ConcurrentRecovery-2027"));
            assertThat(race(2, "/api/auth/recover", request)).containsExactlyInAnyOrder(200, 400);
            expect(401, getReq("/api/me", token));
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
        } finally {
            jdbc.update("UPDATE teacher SET password=? WHERE teacher_id='t_02'", original);
            jdbc.update("DELETE FROM auth_session WHERE user_id='t_02'");
            jdbc.update("DELETE FROM account_recovery WHERE user_id='t_02'");
        }
    }

    @Test void concurrentFailuresShareOneLimitAcrossIndependentTransactions() throws Exception {
        String request = "{\"loginName\":\"unlisted-user\",\"password\":\"wrong\"}";
        var statuses = race(8, "/api/auth/login", request);
        assertThat(statuses).containsExactlyInAnyOrder(401, 401, 401, 401, 401, 429, 429, 429);
        expect(429, postReq("/api/auth/login", null, request));
    }

    @Test void assistedResetRollsBackTogetherAndOnlyOneConcurrentRedemptionCommits() throws Exception {
        String original = jdbc.queryForObject("SELECT password FROM teacher WHERE teacher_id='t_02'", String.class);
        String admin = login("admin01"), token = teacher2Token();
        try {
            String code = ok(postReq("/api/auth/assisted-recovery", admin, """
                    {"targetRole":"TEACHER","targetId":"t_02","identifier":"teacher02",
                     "identityVerified":true,"currentPassword":"123456"}
                    """)).path("code").asText();
            String next = "Assisted reset under contention";
            new TransactionTemplate(transactions).executeWithoutResult(tx -> {
                auth.recover(TEACHER2, code, next);
                assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
                assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log", Integer.class)).isEqualTo(2);
                tx.setRollbackOnly();
            });
            assertThat(jdbc.queryForObject("SELECT password FROM teacher WHERE teacher_id='t_02'", String.class))
                    .isEqualTo(original);
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log", Integer.class)).isOne();
            ok(getReq("/api/me", token));
            String request = om.writeValueAsString(Map.of("loginName", TEACHER2, "code", code, "newPassword", next));
            assertThat(race(2, "/api/auth/recover", request)).containsExactlyInAnyOrder(200, 400);
            expect(401, getReq("/api/me", token));
            ok(getReq("/api/me", admin));
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM account_recovery", Integer.class)).isZero();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log WHERE action_name='临时恢复码重设口令'",
                    Integer.class)).isOne();
        } finally {
            jdbc.update("UPDATE teacher SET password=? WHERE teacher_id='t_02'", original);
            jdbc.update("DELETE FROM auth_session WHERE user_id IN ('t_02','adm_01')");
            jdbc.update("DELETE FROM account_recovery WHERE user_id='t_02'");
            jdbc.update("DELETE FROM campus_log WHERE action_name IN ('签发临时恢复码','临时恢复码重设口令')");
        }
    }

    private List<Integer> race(int count, String path, String body) throws Exception {
        var executor = Executors.newFixedThreadPool(count);
        var ready = new CountDownLatch(count);
        try {
            List<Future<Integer>> calls = new ArrayList<>();
            for (int i = 0; i < count; i++) {
                calls.add(executor.submit(() -> {
                    ready.countDown();
                    if (!ready.await(10, TimeUnit.SECONDS)) throw new TimeoutException();
                    return postReq(path, null, body).andReturn().getResponse().getStatus();
                }));
            }
            List<Integer> result = new ArrayList<>();
            for (var call : calls) result.add(call.get(20, TimeUnit.SECONDS));
            return result;
        } finally {
            executor.shutdownNow();
            assertThat(executor.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
        }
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
