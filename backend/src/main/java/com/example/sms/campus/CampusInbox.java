package com.example.sms.campus;

import com.example.sms.auth.CurrentUser;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class CampusInbox {
    private final JdbcTemplate db;

    public CampusInbox(JdbcTemplate db) { this.db = db; }

    @Transactional
    public void notify(String role, String userId, String text, String tab, String uniqueEventKey) {
        if ("ADMIN".equals(role) && userId == null) {
            for (String id : db.queryForList("select admin_id from campus_admin", String.class)) {
                notify(role, id, text, tab, uniqueEventKey);
            }
            return;
        }
        // Keep the original timestamp and read state when an event is delivered twice.
        db.update("""
                INSERT INTO campus_notice(notice_id,recipient_role,recipient,summary,tab_name,event_key,sent_at)
                VALUES (?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE event_key=event_key
                """, UUID.randomUUID().toString().replace("-", ""), role, userId, text, tab, uniqueEventKey, Times.now());
    }

    public List<Map<String,Object>> list(CurrentUser user) {
        return db.queryForList("""
                SELECT notice_id,summary,tab_name,sent_at,seen_at FROM campus_notice
                WHERE recipient_role=? AND recipient=?
                ORDER BY CASE WHEN seen_at IS NULL THEN 0 ELSE 1 END,sent_at DESC,notice_id DESC LIMIT 150
                """, user.role().name(), user.userId());
    }

    public void markRead(CurrentUser user, String notice) {
        int count = db.update("""
                UPDATE campus_notice SET seen_at=COALESCE(seen_at,?)
                WHERE notice_id=? AND recipient_role=? AND recipient=?
                """, Times.now(), notice, user.role().name(), user.userId());
        if (count == 0) throw ApiException.of(HttpStatus.NOT_FOUND, "NO_NOTICE", "未找到该通知");
    }
}
