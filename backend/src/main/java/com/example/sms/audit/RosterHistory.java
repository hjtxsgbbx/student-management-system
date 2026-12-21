package com.example.sms.audit;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.ApiException;
import com.example.sms.common.RequestIdFilter;
import com.example.sms.common.Times;
import com.example.sms.common.LiveUpdates;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Immutable transitions in the same transaction as the seat or ticket. No names, credentials or grades. */
@Component
public class RosterHistory {
    public enum Action { JOINED, LEFT, QUEUED, CANCELLED, PROMOTED, BLOCKED, DRAWN }

    private final JdbcTemplate db;

    private final LiveUpdates live;

    public RosterHistory(JdbcTemplate db, LiveUpdates live) {
        this.live=live;
        this.db = db;
    }

    @Transactional(propagation = Propagation.MANDATORY)
    public void record(Action action, String course, String student) {
        var actor = AuthContext.get();
        String request = RequestIdFilter.currentId();
        db.update("""
                INSERT INTO roster_event(request_id,event_type,actor_role,actor_id,course_id,student_id,created_at)
                VALUES (?,?,?,?,?,?,?)
                """, request == null ? UUID.randomUUID().toString().replace("-", "") : request,
                action.name(), actor == null ? "SYSTEM" : actor.role().name(),
                actor == null ? "scheduler" : actor.userId(), course, student, Times.now());
        if (action==Action.JOINED || action==Action.LEFT || action==Action.PROMOTED || action==Action.DRAWN) {
            live.calendar("STUDENT",student);
            live.owner(course);
        }
    }

    // Writers hold the campus or course lock. An unversioned legacy deletion is unambiguous only
    // before the first departure or replacement of this type. An old ID must not remove a new seat.
    public void verifyRemoval(String course, String student, String expected, boolean ticket) {
        boolean matches = db.queryForObject("""
                SELECT COALESCE(MAX(event_id),0),
                       COUNT(CASE WHEN event_type='LEFT' THEN 1 END),
                       COUNT(CASE WHEN event_type IN ('CANCELLED','PROMOTED','BLOCKED') THEN 1 END)
                FROM roster_event WHERE course_id=? AND student_id=?
                """, (rs, i) -> expected == null ? rs.getLong(ticket ? 3 : 2) == 0 : expected.equals(rs.getString(1)),
                course, student);
        if (!matches) throw changed();
    }

    public static ApiException changed() {
        return ApiException.of(HttpStatus.CONFLICT, "ROSTER_CHANGED",
                "选课或候补记录已更新，本次操作未执行。请刷新核对后再操作。");
    }
}
