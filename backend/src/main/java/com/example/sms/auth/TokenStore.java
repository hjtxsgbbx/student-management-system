package com.example.sms.auth;

import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * 内存会话表。
 *
 * <p>教学环境够用；生产应换成 Redis 或数据库会话表。
 * 退出只清当前客户端这一个 token（BR14），不做「已在全国所有设备登出」的夸大。
 */
@Component
public class TokenStore {

    private record Session(CurrentUser user, Instant expiresAt) {
    }

    private final Map<String, Session> sessions = new ConcurrentHashMap<>();
    private final Duration timeout;

    public TokenStore(@Value("${app.auth.session-timeout-minutes:120}") long timeoutMinutes) {
        this.timeout = Duration.ofMinutes(timeoutMinutes);
    }

    public String issue(CurrentUser user) {
        String token = UUID.randomUUID().toString().replace("-", "");
        sessions.put(token, new Session(user, Instant.now().plus(timeout)));
        return token;
    }

    /** 解析 token；过期的顺手清掉，命中则滑动续期。 */
    public CurrentUser resolve(String token) {
        if (token == null || token.isBlank()) {
            return null;
        }
        Session session = sessions.get(token);
        if (session == null) {
            return null;
        }
        if (session.expiresAt().isBefore(Instant.now())) {
            sessions.remove(token);
            return null;
        }
        sessions.put(token, new Session(session.user(), Instant.now().plus(timeout)));
        return session.user();
    }

    public void revoke(String token) {
        if (token != null) {
            sessions.remove(token);
        }
    }
}
