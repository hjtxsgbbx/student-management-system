package com.example.sms.schedule;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.OffsetDateTime;
import java.util.List;
import org.springframework.context.event.EventListener;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
class AttendanceService {
    private final ScheduleStore store;
    private final JdbcTemplate jdbc;
    private final EnrollmentGuard guard;
    private final CampusInbox inbox;

    AttendanceService(ScheduleStore store, JdbcTemplate jdbc, EnrollmentGuard guard, CampusInbox inbox) {
        this.store = store;
        this.jdbc = jdbc;
        this.guard = guard;
        this.inbox = inbox;
    }

    record Action(String action, String studentId, String mark, String reason, int version, int sessionVersion) {}
    record Line(String studentId, String name, String sno, String mark, int version,
                String leaveStatus, String leaveReason) {}
    record Change(String studentId, String oldMark, String newMark, String reason, String actorId,
                  OffsetDateTime changedAt) {}
    record CancelledLeave(String studentId, String name, String sno, LocalDate date, LocalTime start,
                          LocalTime end, String status, String reason, String reviewedBy, String cancelledBy,
                          OffsetDateTime cancelledAt) {}
    record Roster(List<Line> students, List<Change> changes, boolean rollTaken, List<CancelledLeave> cancelledLeaves) {}
    private record Lesson(String courseId, int version, boolean taken) {}

    /** Archive before promotion, under the same exclusive campus lock as attendance and rescheduling. */
    @EventListener
    public void onDeparture(EnrollmentGuard.Departure departure) {
        int archived = jdbc.update("""
                INSERT INTO campus_leave_archive
                    (session_id,student_id,version,student_name,sno,session_date,starts_at,ends_at,
                     room_id,leave_status,leave_reason,reviewed_by,cancelled_by,cancelled_at)
                SELECT a.session_id,a.student_id,a.version,a.student_name,a.sno,s.session_date,s.starts_at,s.ends_at,
                       s.room_id,a.leave_status,a.leave_reason,a.reviewed_by,?,?
                FROM campus_attendance a JOIN campus_session s ON s.session_id=a.session_id
                WHERE s.course_id=? AND s.roll_taken=0 AND a.student_id=? AND a.leave_status IS NOT NULL
                """, AuthContext.require().userId(), Times.now(), departure.courseId(), departure.studentId());
        if (archived == 0) return;
        int removed = jdbc.update("""
                DELETE FROM campus_attendance WHERE student_id=? AND leave_status IS NOT NULL
                  AND session_id IN (SELECT session_id FROM campus_session WHERE course_id=? AND roll_taken=0)
                """, departure.studentId(), departure.courseId());
        if (removed != archived) throw new IllegalStateException("请假归档与撤销数量不一致");
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Roster roster(String sessionId) {
        CurrentUser user = AuthContext.require();
        Lesson lesson = accessible(sessionId, user);
        String filter = user.isStudent() ? user.userId() : "";
        // Until roll call begins, the active membership is a preview. Every saved row keeps its own name and number.
        var lines = jdbc.query("""
                SELECT a.student_id,COALESCE(a.student_name,s.name),COALESCE(a.sno,s.sno),a.mark,a.version,
                       a.leave_status,a.leave_reason FROM campus_attendance a
                LEFT JOIN student s ON s.student_id=a.student_id
                WHERE a.session_id=? AND (?='' OR a.student_id=?)
                UNION ALL
                SELECT m.student_id,s.name,s.sno,'UNMARKED',
                       COALESCE((SELECT MAX(v.version) FROM campus_leave_archive v
                                 WHERE v.session_id=? AND v.student_id=m.student_id),0)+1,NULL,NULL
                FROM course_member m JOIN student s ON m.student_id=s.student_id
                WHERE m.course_id=? AND (?='' OR m.student_id=?) AND ?=0
                  AND NOT EXISTS(SELECT 1 FROM campus_attendance a WHERE a.session_id=? AND a.student_id=m.student_id)
                ORDER BY 3
                """, (rs, i) -> new Line(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                        rs.getInt(5), rs.getString(6), rs.getString(7)), sessionId, filter, filter,
                sessionId, lesson.courseId, filter, filter, lesson.taken ? 1 : 0, sessionId);
        var changes = jdbc.query("""
                SELECT student_id,old_mark,new_mark,reason,actor_id,changed_at FROM campus_attendance_change
                WHERE session_id=? AND (?='' OR student_id=?) ORDER BY changed_at DESC,version DESC
                """, (rs, i) -> new Change(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getString(4), user.isStudent() ? null : rs.getString(5),
                Times.of(rs.getTimestamp(6).toLocalDateTime())), sessionId, filter, filter);
        var cancelled = jdbc.query("""
                SELECT student_id,student_name,sno,session_date,starts_at,ends_at,leave_status,leave_reason,
                       reviewed_by,cancelled_by,cancelled_at
                FROM campus_leave_archive WHERE session_id=? AND (?='' OR student_id=?)
                ORDER BY cancelled_at DESC,version DESC,student_id
                """, (rs, i) -> new CancelledLeave(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getObject(4, LocalDate.class), rs.getObject(5, LocalTime.class), rs.getObject(6, LocalTime.class),
                rs.getString(7), rs.getString(8), user.isStudent() ? null : rs.getString(9),
                user.isStudent() ? null : rs.getString(10), Times.of(rs.getTimestamp(11).toLocalDateTime())),
                sessionId, filter, filter);
        return new Roster(lines, changes, lesson.taken, cancelled);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Roster update(String sessionId, Action action) {
        CurrentUser user = AuthContext.require();
        guard.lock();
        Lesson lesson = accessible(sessionId, user);
        if (user.isStudent() != "LEAVE".equals(action.action)
                || user.isStudent() && !user.userId().equals(action.studentId)) throw AuthContext.forbidden();
        if (action.sessionVersion != lesson.version) throw conflict("STALE_SESSION", "课次已调整，请刷新后重试");
        Line line = roster(sessionId).students.stream().filter(s -> s.studentId.equals(action.studentId))
                .findFirst().orElseThrow(() -> ApiException.of(HttpStatus.NOT_FOUND, "NO_STUDENT", "不在本课次名单"));
        if (line.version != action.version) throw conflict("STALE_ATTENDANCE", "考勤状态已变化，请刷新后重试");
        switch (action.action == null ? "" : action.action) {
            case "LEAVE" -> request(sessionId, line, action, lesson);
            case "APPROVE", "REJECT" -> decide(sessionId, line, action, user);
            case "MARK" -> mark(sessionId, line, action, user, lesson);
            default -> throw ValidationEx.field("action", null, "请指定考勤操作");
        }
        return roster(sessionId);
    }

    private Lesson accessible(String sessionId, CurrentUser user) {
        Lesson lesson = jdbc.query("""
                SELECT course_id,version,roll_taken FROM campus_session WHERE session_id=? AND kind='CLASS'
                """, (rs, i) -> new Lesson(rs.getString(1), rs.getInt(2), rs.getBoolean(3)), sessionId)
                .stream().findFirst().orElseThrow(() -> ApiException.of(HttpStatus.NOT_FOUND, "NO_LESSON", "未找到上课安排"));
        if (user.isStudent()) {
            if (!store.member(lesson.courseId, user.userId())) throw AuthContext.forbidden();
        } else {
            store.managed(lesson.courseId);
        }
        return lesson;
    }

    private void request(String sessionId, Line line, Action action, Lesson lesson) {
        if (line.leaveStatus != null || !"UNMARKED".equals(line.mark)) {
            throw conflict("LEAVE_CLOSED", "该课次已经点名或已申请过请假");
        }
        String reason = ScheduleStore.text(action.reason, "reason", 240);
        snapshot(sessionId, lesson.courseId, line.studentId);
        jdbc.update("""
                UPDATE campus_attendance SET leave_status='PENDING',leave_reason=?,version=version+1
                WHERE session_id=? AND student_id=?
                """, reason, sessionId, line.studentId);
        inbox.notify("TEACHER", store.course(lesson.courseId).teacherId(), "有新的课次请假申请", "attendance",
                "leave-" + sessionId + "-" + line.studentId + "-" + (line.version + 1));
    }

    private void decide(String sessionId, Line line, Action action, CurrentUser user) {
        if (!"PENDING".equals(line.leaveStatus)) throw conflict("NOT_PENDING", "没有待处理的请假申请");
        boolean approved = "APPROVE".equals(action.action);
        jdbc.update("""
                UPDATE campus_attendance SET mark=?,leave_status=?,reviewed_by=?,version=version+1
                WHERE session_id=? AND student_id=?
                """, approved ? "LEAVE" : line.mark, approved ? "APPROVED" : "REJECTED",
                user.userId(), sessionId, line.studentId);
        inbox.notify("STUDENT", line.studentId, approved ? "课次请假已批准" : "课次请假未获批准", "attendance",
                "leave-result-" + sessionId + "-" + line.studentId + "-" + line.version);
    }

    private void mark(String sessionId, Line line, Action action, CurrentUser user, Lesson lesson) {
        if (!"PRESENT".equals(action.mark) && !"ABSENT".equals(action.mark)) {
            throw ValidationEx.field("mark", action.mark, "请选择出勤或缺勤");
        }
        if ("PENDING".equals(line.leaveStatus) || "LEAVE".equals(line.mark)) {
            throw conflict("LEAVE_EXISTS", "待审批或已批准请假不能直接改为出缺勤");
        }
        if (line.mark.equals(action.mark)) return;
        if (!lesson.taken) {
            snapshot(sessionId, lesson.courseId, "");
            jdbc.update("UPDATE campus_session SET roll_taken=1 WHERE session_id=?", sessionId);
        }
        if (!"UNMARKED".equals(line.mark)) {
            String reason = ScheduleStore.text(action.reason, "reason", 240);
            jdbc.update("""
                    INSERT INTO campus_attendance_change
                        (session_id,student_id,version,old_mark,new_mark,reason,actor_id,changed_at)
                    VALUES (?,?,?,?,?,?,?,?)
                    """, sessionId, line.studentId, line.version + 1, line.mark, action.mark, reason, user.userId(), Times.now());
        }
        jdbc.update("UPDATE campus_attendance SET mark=?,version=version+1 WHERE session_id=? AND student_id=?",
                action.mark, sessionId, line.studentId);
    }

    private void snapshot(String sessionId, String courseId, String student) {
        jdbc.update("""
                INSERT INTO campus_attendance(session_id,student_id,student_name,sno,version)
                SELECT ?,m.student_id,s.name,s.sno,
                       COALESCE((SELECT MAX(v.version) FROM campus_leave_archive v
                                 WHERE v.session_id=? AND v.student_id=m.student_id),0)+1
                FROM course_member m JOIN student s ON s.student_id=m.student_id
                LEFT JOIN campus_attendance a ON a.student_id=m.student_id AND a.session_id=?
                WHERE m.course_id=? AND (?='' OR m.student_id=?) AND a.student_id IS NULL
                """, sessionId, sessionId, sessionId, courseId, student, student);
    }
}
