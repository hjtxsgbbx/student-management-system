package com.example.sms.auth;

import com.example.sms.common.ApiException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/** Reserve before verifying expensive credentials. Failures survive the auth transaction rollback. */
@Component
public class AuthAttempts {
    private static final long WINDOW_MS = 300_000;
    private static final int ACCOUNT_LIMIT = 5;
    private static final int ADDRESS_LIMIT = 30;
    // Queue before reserving attempts or borrowing a connection.
    private final Semaphore loginSlots;
    private final long loginWaitMillis;
    private final JdbcTemplate db;
    private final TransactionTemplate transaction;

    public AuthAttempts(JdbcTemplate db, PlatformTransactionManager manager,
                        @Value("${app.auth.login-concurrency:8}") int concurrency,
                        @Value("${app.auth.login-wait-millis:10000}") long waitMillis) {
        if (concurrency < 1 || concurrency >= ADDRESS_LIMIT || waitMillis < 0) {
            throw new IllegalArgumentException("登录并发数应为 1 至 29，排队时间不能为负数");
        }
        loginSlots = new Semaphore(concurrency, true);
        loginWaitMillis = waitMillis;
        this.db = db;
        transaction = new TransactionTemplate(manager);
    }

    public <T> T check(String operation, String login, HttpServletRequest request, HttpServletResponse response,
                       Supplier<T> verify) {
        if (!"login".equals(operation)) return checkAttempts(operation, login, request, response, verify);
        boolean acquired = false;
        try {
            acquired = loginSlots.tryAcquire(loginWaitMillis, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        if (!acquired) {
            response.setHeader("Retry-After", "1");
            throw ApiException.withDetails(HttpStatus.SERVICE_UNAVAILABLE, "LOGIN_BUSY",
                    "登录请求较多，请在 1 秒后重试", Map.of("retryAfterSeconds", 1));
        }
        try {
            return checkAttempts(operation, login, request, response, verify);
        } finally {
            loginSlots.release();
        }
    }

    private <T> T checkAttempts(String operation, String login, HttpServletRequest request,
                                HttpServletResponse response, Supplier<T> verify) {
        String prefix = operation + ":";
        String address = TokenStore.digest(prefix + "address:" + request.getRemoteAddr());
        Reservation slot = transaction.execute(tx -> {
            Bucket source = reserve(address, ADDRESS_LIMIT);
            if (source.full()) return new Reservation(source, null);
            // Use the database's own case/accent rules, including aliases under MySQL collation.
            String key = canonicalLogin(login);
            Bucket account = reserve(TokenStore.digest(prefix + "login:" + key), ACCOUNT_LIMIT);
            return new Reservation(source, account);
        });
        if (slot.source().full() || slot.account().full()) {
            long until = slot.source().full() ? slot.source().expiresAt() : slot.account().expiresAt();
            long delay = Math.max(1, (until - System.currentTimeMillis() + 999) / 1000);
            response.setHeader("Retry-After", Long.toString(delay));
            throw ApiException.withDetails(HttpStatus.TOO_MANY_REQUESTS, "RATE_LIMITED",
                    "尝试次数过多，请在 " + delay + " 秒后重试", Map.of("retryAfterSeconds", delay));
        }
        T result = verify.get();
        // Refund only this attempt. A successful login to another account must
        // never clear a source's history of failed attempts.
        transaction.executeWithoutResult(tx -> {
            release(slot.source());
            release(slot.account());
        });
        return result;
    }

    private String canonicalLogin(String value) {
        String login = value == null ? "" : value.trim();
        if (login.length() > 128) return "<oversize>";
        // Separate columns avoid combining legacy tables' different MySQL collations.
        String canonical = db.queryForObject("""
                SELECT (SELECT login_name FROM campus_admin WHERE login_name=?),
                       (SELECT login_name FROM teacher WHERE login_name=?),
                       (SELECT login_name FROM student WHERE login_name=?)
                """, (rs, n) -> {
            for (int i = 1; i <= 3; i++) {
                String found = rs.getString(i);
                if (found != null) return found;
            }
            return login;
        }, login, login, login);
        return canonical.toLowerCase(Locale.ROOT);
    }

    /** Allow login with the replacement password. The address-wide limit still applies. */
    void recovered(String login) {
        String key = canonicalLogin(login);
        db.update("DELETE FROM auth_attempt WHERE bucket_hash IN (?,?)",
                TokenStore.digest("login:login:" + key), TokenStore.digest("reauth:login:" + key));
    }

    private Bucket reserve(String key, int limit) {
        db.update("""
                INSERT INTO auth_attempt (bucket_hash, attempts, expires_at) VALUES (?, 0, 0)
                ON DUPLICATE KEY UPDATE bucket_hash=bucket_hash
                """, key);
        Bucket bucket = db.queryForObject("""
                SELECT attempts,expires_at FROM auth_attempt WHERE bucket_hash=? FOR UPDATE
                """, (rs, n) -> new Bucket(key, rs.getLong(2), rs.getInt(1) >= limit), key);
        long now = System.currentTimeMillis();
        if (bucket.expiresAt() <= now) {
            db.update("UPDATE auth_attempt SET attempts=1, expires_at=? WHERE bucket_hash=?", now + WINDOW_MS, key);
            return new Bucket(key, now + WINDOW_MS, false);
        }
        if (!bucket.full()) db.update("UPDATE auth_attempt SET attempts=attempts+1 WHERE bucket_hash=?", key);
        return bucket;
    }

    private void release(Bucket bucket) {
        db.update("UPDATE auth_attempt SET attempts=attempts-1 WHERE bucket_hash=? AND expires_at=? AND attempts>0",
                bucket.key(), bucket.expiresAt());
    }

    @Scheduled(fixedDelayString = "${app.auth.cleanup-interval-millis:600000}", initialDelay = 600000)
    public void cleanup() {
        db.update("DELETE FROM auth_attempt WHERE expires_at<=?", System.currentTimeMillis());
    }

    private record Bucket(String key, long expiresAt, boolean full) {}
    private record Reservation(Bucket source, Bucket account) {}
}
