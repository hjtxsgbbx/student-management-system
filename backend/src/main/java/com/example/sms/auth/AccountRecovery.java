package com.example.sms.auth;

import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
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
        return issue(user, passwordHash, null);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public Map<String, Object> issueAssisted(CurrentUser operator, CurrentUser user, String passwordHash) {
        return issue(user, passwordHash, operator);
    }

    private Map<String, Object> issue(CurrentUser user, String passwordHash, CurrentUser operator) {
        byte[] bytes = new byte[16];
        random.nextBytes(bytes);
        String code = HexFormat.of().withUpperCase().formatHex(bytes);
        String hash = digest(user, passwordHash, code);
        Duration lifetime = operator == null ? Duration.ofDays(180) : Duration.ofMinutes(15);
        Instant expires = Instant.ofEpochMilli(System.currentTimeMillis()).plus(lifetime);
        revoke(user);
        db.update("INSERT INTO account_recovery (role,user_id,code_hash,expires_at) VALUES (?,?,?,?)",
                user.role().name(), user.userId(), hash, expires.toEpochMilli());
        String formatted = code.replaceAll("(.{4})(?=.)", "$1-");
        if (operator == null) return Map.of("code", formatted, "expiresAt", expires.toString());
        db.update("INSERT INTO campus_log(event_id,actor,action_name,details,created_at) VALUES (?,?,?,?,?)",
                issueEventId(hash), operator.name() + " · " + operator.userId(), "签发临时恢复码",
                "当面核验证件 · " + user.role() + " · " + user.userId(), Times.now());
        return Map.of("code", formatted, "expiresAt", expires.toString(), "loginName", user.loginName());
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public String verify(CurrentUser user, String passwordHash, String code) {
        if (code == null || code.length() > 128 || passwordHash == null) throw invalid();
        String normalized = code.strip().replace("-", "").toUpperCase(Locale.ROOT);
        if (!normalized.matches("[A-F0-9]{32}")) throw invalid();
        var hashes = db.queryForList("""
                SELECT code_hash FROM account_recovery WHERE role=? AND user_id=? AND expires_at>? FOR UPDATE
                """, String.class, user.role().name(), user.userId(), System.currentTimeMillis());
        if (hashes.isEmpty() || !MessageDigest.isEqual(hashes.get(0).getBytes(StandardCharsets.US_ASCII),
                digest(user, passwordHash, normalized).getBytes(StandardCharsets.US_ASCII))) throw invalid();
        return issueEventId(hashes.get(0));
    }

    // Only assisted codes have a matching issue event. Link the two events without logging code_hash.
    private static String issueEventId(String hash) {
        return TokenStore.digest("assisted-recovery:" + hash).substring(0, 32);
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void recordAssistedCompletion(CurrentUser user, String eventId) {
        db.update("""
                INSERT INTO campus_log(event_id,actor,action_name,details,created_at)
                SELECT ?, ?, '临时恢复码重设口令', CONCAT('签发人 ',actor,' · 签发记录 ',event_id), ?
                FROM campus_log WHERE event_id=? AND action_name='签发临时恢复码'
                """, UUID.randomUUID().toString().replace("-", ""), user.name() + " · " + user.userId(),
                Times.now(), eventId);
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
