package com.example.sms.auth;

import com.example.sms.common.ApiException;
import com.example.sms.campus.CampusAccounts;
import com.example.sms.common.Role;
import com.example.sms.domain.Student;
import com.example.sms.domain.Teacher;
import com.example.sms.mapper.StudentMapper;
import com.example.sms.mapper.TeacherMapper;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Propagation;

/** Shared JDBC sessions. Raw bearer tokens are returned once, never persisted. */
@Component
public class TokenStore {
    private final CampusAccounts accounts;
    private final JdbcTemplate jdbc;
    private final TeacherMapper teachers;
    private final StudentMapper students;
    private final SecureRandom random = new SecureRandom();
    private final long idleMillis;
    private final long absoluteMillis;

    public TokenStore(CampusAccounts accounts, JdbcTemplate jdbc, TeacherMapper teachers, StudentMapper students,
                      @Value("${app.auth.session-timeout-minutes:120}") long idleMinutes,
                      @Value("${app.auth.absolute-session-timeout-hours:12}") long absoluteHours) {
        if (idleMinutes < 1 || idleMinutes > 1440 || absoluteHours < 1 || absoluteHours > 168) {
            throw new IllegalArgumentException("Invalid session lifetime");
        }
        this.jdbc = jdbc;
        this.accounts = accounts;
        this.teachers = teachers;
        this.students = students;
        this.idleMillis = idleMinutes * 60_000;
        this.absoluteMillis = absoluteHours * 3_600_000;
    }

    /** Called while AuthService holds the account row lock. */
    @Transactional
    public String issue(CurrentUser user) {
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        long now = System.currentTimeMillis();
        jdbc.update("INSERT INTO auth_session (session_id,token_hash,user_id,role,created_at,last_seen_at,expires_at,absolute_expires_at) VALUES (?,?,?,?,?,?,?,?)",
                UUID.randomUUID().toString().replace("-", ""), digest(token), user.userId(), user.role().name(),
                now, now, Math.min(now + idleMillis, now + absoluteMillis), now + absoluteMillis);
        return token;
    }

    @Transactional
    public CurrentUser resolve(String token) {
        if (!validToken(token)) return null;
        long now = System.currentTimeMillis();
        String hash = digest(token);
        // Conditional UPDATE never recreates or extends an expired/revoked row.
        int touched = jdbc.update("UPDATE auth_session SET last_seen_at=GREATEST(last_seen_at,?), expires_at=LEAST(absolute_expires_at,GREATEST(expires_at,?)) WHERE token_hash=? AND expires_at>? AND absolute_expires_at>?",
                now, now + idleMillis, hash, now, now);
        if (touched == 0) return null;
        return account(token,hash,now);
    }

    /** Background updates must not extend a browser's idle timeout. */
    @Transactional
    public CurrentUser inspect(String token) {
        return validToken(token)?account(token,digest(token),System.currentTimeMillis()):null;
    }

    private CurrentUser account(String token,String hash,long now) {
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT user_id,role FROM auth_session WHERE token_hash=? AND expires_at>? AND absolute_expires_at>?",
                hash,now,now);
        if (rows.isEmpty()) return null;
        String id = (String) rows.get(0).get("user_id");
        if (Role.ADMIN.name().equals(rows.get(0).get("role"))) {
            CurrentUser admin = accounts.resolve(id);
            if (admin != null) return admin;
        } else if (Role.TEACHER.name().equals(rows.get(0).get("role"))) {
            Teacher teacher = teachers.findById(id);
            if (teacher != null && accounts.enabled(id)) return new CurrentUser(id, teacher.getLoginName(), teacher.getName(), Role.TEACHER, teacher.getDepartment());
        } else if (Role.STUDENT.name().equals(rows.get(0).get("role"))) {
            Student student = students.findById(id);
            if (student != null && student.getLoginName() != null) return new CurrentUser(id, student.getLoginName(), student.getName(), Role.STUDENT, null);
        }
        revoke(token);
        return null;
    }

    public Map<String, Object> sessions(CurrentUser user, String token) {
        long now = System.currentTimeMillis();
        List<SessionView> rows = jdbc.query("SELECT session_id,token_hash,created_at,last_seen_at,expires_at,absolute_expires_at FROM auth_session WHERE user_id=? AND role=? AND expires_at>? AND absolute_expires_at>? ORDER BY created_at DESC,session_id DESC",
                (rs, n) -> new SessionView(rs.getString("session_id"),
                        Instant.ofEpochMilli(rs.getLong("created_at")).toString(),
                        Instant.ofEpochMilli(rs.getLong("last_seen_at")).toString(),
                        Instant.ofEpochMilli(rs.getLong("expires_at")).toString(),
                        Instant.ofEpochMilli(rs.getLong("absolute_expires_at")).toString(),
                        rs.getString("token_hash").equals(digest(token))),
                user.userId(), user.role().name(), now, now);
        return Map.of("items", rows, "idleTimeoutMinutes", idleMillis / 60_000,
                "absoluteTimeoutMinutes", absoluteMillis / 60_000);
    }

    @Transactional
    public boolean revokeSession(CurrentUser user, String sessionId, String token) {
        requireActiveForMutation(user, token);
        List<String> rows = jdbc.query("SELECT token_hash FROM auth_session WHERE session_id=? AND user_id=? AND role=?",
                (rs,n) -> rs.getString(1), sessionId, user.userId(), user.role().name());
        if (rows.isEmpty()) throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "会话不存在或已经撤销");
        jdbc.update("DELETE FROM auth_session WHERE session_id=? AND user_id=? AND role=?", sessionId, user.userId(), user.role().name());
        return rows.get(0).equals(digest(token));
    }

    @Transactional
    public int revokeOthers(CurrentUser user, String token) {
        requireActiveForMutation(user, token);
        return jdbc.update("DELETE FROM auth_session WHERE user_id=? AND role=? AND token_hash<>?", user.userId(), user.role().name(), digest(token));
    }

    /** Account -> caller session is the same lock order used by login and password change. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void requireActiveForMutation(CurrentUser user, String token) {
        if (!validToken(token)) throw unauthorized();
        boolean accountExists = switch (user.role()) {
            case ADMIN -> {
                var admin = accounts.forLogin(user.loginName());
                yield admin != null && admin.user().userId().equals(user.userId());
            }
            case TEACHER -> teachers.findByIdForUpdate(user.userId()) != null && accounts.enabled(user.userId());
            case STUDENT -> students.findByIdForUpdate(user.userId()) != null;
        };
        if (!accountExists) throw unauthorized();
        long now = System.currentTimeMillis();
        List<String> sessions = jdbc.query("SELECT session_id FROM auth_session WHERE token_hash=? AND user_id=? AND role=? AND expires_at>? AND absolute_expires_at>? FOR UPDATE",
                (rs, n) -> rs.getString(1), digest(token), user.userId(), user.role().name(), now, now);
        if (sessions.isEmpty()) throw unauthorized();
    }

    private static ApiException unauthorized() {
        return ApiException.of(HttpStatus.UNAUTHORIZED, "UNAUTHORIZED", "登录已过期，请重新登录");
    }

    public void revokeAll(CurrentUser user) {
        jdbc.update("DELETE FROM auth_session WHERE user_id=? AND role=?", user.userId(), user.role().name());
    }

    public void revoke(String token) {
        if (validToken(token)) jdbc.update("DELETE FROM auth_session WHERE token_hash=?", digest(token));
    }

    @Scheduled(fixedDelayString = "${app.auth.cleanup-interval-millis:600000}", initialDelay = 600000)
    public void cleanup() {
        long now = System.currentTimeMillis();
        jdbc.update("DELETE FROM auth_session WHERE expires_at<=? OR absolute_expires_at<=?", now, now);
    }

    private static boolean validToken(String token) {
        return token != null && token.matches("[A-Za-z0-9_-]{43}");
    }
    static String digest(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException ex) { throw new IllegalStateException(ex); }
    }

    public record SessionView(String sessionId, String createdAt, String lastSeenAt, String expiresAt,
                              String absoluteExpiresAt, boolean current) { }
}
