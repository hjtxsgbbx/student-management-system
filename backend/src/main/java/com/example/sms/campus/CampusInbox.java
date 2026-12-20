package com.example.sms.campus;

import com.example.sms.auth.CurrentUser;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.common.LiveUpdates;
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

    private final LiveUpdates live;

    public CampusInbox(JdbcTemplate db, LiveUpdates live) { this.db = db; this.live = live; }

    @Transactional
    public void notify(String role, String userId, String text, String tab, String uniqueEventKey) {
        if ("ADMIN".equals(role) && userId == null) {
            for (String id : db.queryForList("select admin_id from campus_admin", String.class)) {
                notify(role, id, text, tab, uniqueEventKey);
            }
            return;
        }
        if ("STUDENT".equals(role) && "transcript".equals(tab)) live.grade(role,userId);
        // Keep the original timestamp and read state when an event is delivered twice.
        db.update("""
                INSERT INTO campus_notice(notice_id,recipient_role,recipient,summary,tab_name,event_key,sent_at)
                VALUES (?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE event_key=event_key
                """, UUID.randomUUID().toString().replace("-", ""), role, userId, text, tab, uniqueEventKey, Times.now());
    }

    public void teachingTransfer(String course,String before,String after) {
        live.timetable(course);
        if (!before.equals(after)) live.calendar("TEACHER",before);
    }

    public void gradesPublished(String teacher) {
        live.grade("TEACHER",teacher);
    }

    int unread(CurrentUser user) {
        return db.queryForObject("""
                SELECT COUNT(*) FROM campus_notice WHERE recipient_role=? AND recipient=? AND seen_at IS NULL
                """, Integer.class, user.role().name(), user.userId());
    }

    @Transactional(readOnly = true, isolation = org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public Map<String,Object> page(CurrentUser user, String q, boolean unreadOnly, int page, int size) {
        String role = user.role().name();
        String search = q.strip();
        String from = """
                FROM campus_notice WHERE recipient_role=? AND recipient=? AND LOCATE(LOWER(?),LOWER(summary))>0
                """ + (unreadOnly ? " AND seen_at IS NULL " : "");
        int total = db.queryForObject("SELECT COUNT(*) " + from, Integer.class, role, user.userId(), search);
        PageWindow window = PageWindow.of(page, size, total);
        var notices = db.queryForList("SELECT notice_id,summary,tab_name,sent_at,seen_at " + from + """
                ORDER BY CASE WHEN seen_at IS NULL THEN 0 ELSE 1 END,sent_at DESC,notice_id DESC LIMIT ? OFFSET ?
                """, role,user.userId(),search,size,window.offset());
        return Map.of("notices", notices, "total", total, "page", window.page(), "size", size, "unread", unread(user));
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
