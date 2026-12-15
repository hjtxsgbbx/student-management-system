package com.example.sms.auth;

import com.example.sms.common.ApiException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** The caller holds the account lock through verification, password change and revocation. */
@Component
public class AccountRecovery {
    private final JdbcTemplate db;
    private final SecureRandom random = new SecureRandom();

    public AccountRecovery(JdbcTemplate db) {
        this.db = db;
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public Map<String, Object> issue(CurrentUser user, String passwordHash) {
        byte[] bytes = new byte[16];
        random.nextBytes(bytes);
        String code = HexFormat.of().withUpperCase().formatHex(bytes);
        long expires = System.currentTimeMillis() + Duration.ofDays(180).toMillis();
        revoke(user);
        db.update("INSERT INTO account_recovery (role,user_id,code_hash,expires_at) VALUES (?,?,?,?)",
                user.role().name(), user.userId(), digest(user, passwordHash, code), expires);
        return Map.of("code", code.replaceAll("(.{4})(?=.)", "$1-"), "expiresAt", Instant.ofEpochMilli(expires).toString());
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void verify(CurrentUser user, String passwordHash, String code) {
        if (code == null || code.length() > 128 || passwordHash == null) throw invalid();
        String normalized = code.strip().replace("-", "").toUpperCase(Locale.ROOT);
        if (!normalized.matches("[A-F0-9]{32}")) throw invalid();
        var hashes = db.queryForList("""
                SELECT code_hash FROM account_recovery WHERE role=? AND user_id=? AND expires_at>? FOR UPDATE
                """, String.class, user.role().name(), user.userId(), System.currentTimeMillis());
        if (hashes.isEmpty() || !MessageDigest.isEqual(hashes.get(0).getBytes(StandardCharsets.US_ASCII),
                digest(user, passwordHash, normalized).getBytes(StandardCharsets.US_ASCII))) throw invalid();
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void revoke(CurrentUser user) {
        db.update("DELETE FROM account_recovery WHERE role=? AND user_id=?", user.role().name(), user.userId());
    }

    @Scheduled(fixedDelayString = "${app.auth.cleanup-interval-millis:600000}", initialDelay = 600000)
    public void cleanup() {
        db.update("DELETE FROM account_recovery WHERE expires_at<=?", System.currentTimeMillis());
    }

    private static String digest(CurrentUser user, String passwordHash, String code) {
        return TokenStore.digest(user.role() + ":" + user.userId() + ":" + passwordHash + ":" + code);
    }

    static ApiException invalid() {
        return ApiException.of(HttpStatus.BAD_REQUEST, "RECOVERY_INVALID", "登录名或恢复码无效，或恢复码已过期");
    }
}
