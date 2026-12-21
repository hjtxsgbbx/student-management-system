package com.example.sms.schedule;

import com.example.sms.audit.RosterHistory;
import com.example.sms.common.ApiException;
import java.time.LocalDate;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/** The campus row fences timetable and roster changes from concurrent admissions. */
@Component
public class EnrollmentGuard {
    private final JdbcTemplate jdbc;
    private final ApplicationEventPublisher events;
    private final boolean sharedAdmissions;
    private final AcademicRules rules;
    private final RosterHistory history;

    EnrollmentGuard(JdbcTemplate jdbc, ApplicationEventPublisher events, AcademicRules rules, RosterHistory history,
                           @Value("${spring.datasource.driver-class-name}") String driver) {
        this.jdbc = jdbc;
        this.rules = rules;
        this.history = history;
        this.events = events;
        this.sharedAdmissions = "com.mysql.cj.jdbc.Driver".equals(driver);
    }

    public void lock() {
        jdbc.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE", Integer.class);
    }

    /** Lock order is campus, course, students in stable order, then scoresheet.
     * A shared campus lock must never be upgraded during admission. Other writers
     * still take the exclusive lock. H2 has no shared row lock syntax. */
    void lockAdmission(String courseId) {
        if (sharedAdmissions) {
            jdbc.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR SHARE", Integer.class);
        } else {
            lock();
        }
        // Read the admissions snapshot only after the previous applicant has committed.
        jdbc.queryForList("SELECT course_id FROM course WHERE course_id=? FOR UPDATE", String.class, courseId);
    }

    public void checkHandoff(String courseId, String nextTeacherId) {
        if (count("""
                SELECT COUNT(*) FROM campus_session a
                JOIN campus_session b ON a.session_date=b.session_date AND a.starts_at<b.ends_at AND a.ends_at>b.starts_at
                JOIN course c ON c.course_id=b.course_id
                WHERE a.course_id=? AND b.course_id<>a.course_id AND c.owner_teacher_id=?
                """, courseId, nextTeacherId) > 0) {
            throw conflict("TEACHER_CONFLICT", "接任教师的课表或考试时间冲突，请先调整安排");
        }
    }

    record Seats(int limit, int used, LocalDate ends, LocalDate opens,
                 LocalDate closes, boolean joined, boolean queued, boolean blocked, boolean lottery, boolean policy) {
        void requireOrdinary() {
            if (lottery) throw conflict("PRESELECTION", "预选中，请通过教务申请参加抽签");
        }

        boolean open(LocalDate today) {
            return !today.isAfter(ends) && !today.isAfter(closes) && (opens == null || !today.isBefore(opens));
        }

        void requireOpen(boolean teacher) {
            LocalDate today = LocalDate.now();
            if (today.isAfter(ends)) throw conflict("TERM_CLOSED", "学期已结束，不能新增成员或递补");
            if (today.isAfter(closes)) throw conflict("ADD_CLOSED", "已过选课截止日期，不能新增成员或递补");
            if (!teacher && opens != null && today.isBefore(opens)) {
                throw conflict("ADD_NOT_OPEN", "选课将于 " + opens + " 开放");
            }
        }
    }

    /** Read membership, ticket and seat limits together while holding the course lock. */
    Seats seats(String courseId, String studentId) {
        return seats(courseId, studentId, null, null);
    }

    Seats seats(String courseId, String studentId, OfferingSnapshot expected, String rosterVersion) {
        return jdbc.query("""
                SELECT o.course_id,o.capacity,t.ends_on,o.add_opens_on,
                  COALESCE(o.add_closes_on,t.ends_on) AS add_deadline,
                  (SELECT MIN(r.capacity) FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
                   WHERE s.course_id=o.course_id) AS room_limit,
                  (SELECT COUNT(*) FROM course_member m WHERE m.course_id=o.course_id) AS used_count,
                  m.student_id,q.ticket,q.blocked_reason,o.revision,o.subject_code,c.owner_teacher_id,
                  EXISTS(SELECT 1 FROM academic_lottery l WHERE l.course_id=o.course_id AND l.drawn_at IS NULL) AS lottery,
                  EXISTS(SELECT 1 FROM academic_policy p WHERE p.term_id=o.term_id) AS has_policy,
                  (SELECT COALESCE(MAX(e.event_id),0) FROM roster_event e
                     WHERE e.course_id=o.course_id AND e.student_id=?) AS roster_version
                FROM campus_offering o
                JOIN course c ON c.course_id=o.course_id
                JOIN campus_term t ON t.term_id=o.term_id
                LEFT JOIN course_member m ON m.course_id=o.course_id AND m.student_id=?
                LEFT JOIN campus_waitlist q ON q.course_id=o.course_id AND q.student_id=?
                WHERE o.course_id=?
                """, (rs, n) -> {
            if (!courseId.equals(rs.getString("course_id"))) throw noOffering();
            if (expected != null) expected.verify(rs.getInt("revision"), rs.getString("subject_code"),
                    rs.getString("owner_teacher_id"), true);
            if (rosterVersion != null && !rosterVersion.equals(rs.getString("roster_version"))) throw RosterHistory.changed();
            int capacity = rs.getInt("capacity");
            Integer room = rs.getObject("room_limit", Integer.class);
            return new Seats(room == null ? capacity : Math.min(room, capacity),
                    rs.getInt("used_count"), rs.getObject("ends_on", LocalDate.class),
                    rs.getObject("add_opens_on", LocalDate.class), rs.getObject("add_deadline", LocalDate.class),
                    rs.getString("student_id") != null, rs.getObject("ticket") != null, rs.getString("blocked_reason") != null,
                    rs.getBoolean("lottery"), rs.getBoolean("has_policy"));
        }, studentId, studentId, studentId, courseId).stream().findFirst().orElse(null);
    }

    static ApiException noOffering() {
        return ApiException.of(HttpStatus.NOT_FOUND, "NO_OFFERING", "未找到学期开课记录");
    }

    public void checkAdd(String courseId, List<String> studentIds) {
        if (studentIds.isEmpty()) return;
        Seats seats = seats(courseId, "");
        if (seats == null) return; // Historical courses have no elective seat limit.
        seats.requireOpen(true);
        seats.requireOrdinary();
        if (seats.used + studentIds.size() > seats.limit) {
            throw conflict("COURSE_FULL", "课程或上课、考试教室容量不足，剩余 "
                    + Math.max(0, seats.limit - seats.used) + " 个名额");
        }
        List<String> head = jdbc.queryForList("""
                SELECT student_id FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL
                ORDER BY ticket LIMIT 1
                """, String.class, courseId);
        if (!head.isEmpty() && !studentIds.equals(head)) {
            throw conflict("WAITLIST_FIRST", "请先按申请顺序递补候补学生");
        }
        for (String studentId : studentIds) {
            String reason = clash(courseId, studentId);
            if (reason != null) throw conflict("ENROLLMENT_CONFLICT", reason);
        }
    }

    // Use the identical, half-open time intervals for the catalog preview and the locked check.
    static final String STUDENT_OVERLAPS = """
            FROM campus_session a
            JOIN campus_session b ON a.session_date=b.session_date AND a.starts_at<b.ends_at AND a.ends_at>b.starts_at
              AND b.course_id<>a.course_id
            JOIN course_member m ON m.course_id=b.course_id
            """;

    String clash(String courseId, String studentId) {
        return rules.check(courseId, studentId, rawClash(courseId,studentId));
    }

    String rawClash(String courseId, String studentId) {
        return rawClash(courseId,studentId,"");
    }

    // A verified switch removes only the original section. All other subjects and sessions still count.
    String rawClash(String courseId, String studentId, String replacing) {
        return jdbc.queryForObject("""
                SELECT CASE
                  WHEN EXISTS (
                    SELECT 1 FROM campus_offering a
                    JOIN campus_offering b ON a.term_id=b.term_id AND UPPER(a.subject_code)=UPPER(b.subject_code)
                    JOIN course_member m ON m.course_id=b.course_id
                    WHERE a.course_id=? AND b.course_id<>a.course_id AND m.student_id=? AND b.course_id<>?
                  ) THEN '同一学期已选同代码课程'
                  WHEN EXISTS (
                    SELECT 1
                """ + STUDENT_OVERLAPS + """
                    WHERE a.course_id=? AND m.student_id=? AND b.course_id<>?
                  ) THEN '与已选课程的上课或考试时间冲突'
                END
                """, String.class, courseId, studentId, replacing, courseId, studentId, replacing);
    }

    public void clearTicket(String courseId, String studentId) {
        if (jdbc.update("DELETE FROM campus_waitlist WHERE course_id=? AND student_id=?", courseId, studentId) > 0) {
            history.record(RosterHistory.Action.CANCELLED, courseId, studentId);
        }
        cancelDeadline(courseId,studentId);
    }

    public void cancelDeadline(String courseId, String studentId) {
        StudentReminders.pruneDeadlines(jdbc,courseId,LocalDate.now(),studentId);
    }

    public void clearDeadlinesAfterAdmission(String courseId, String studentId) {
        jdbc.update("""
                DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND recipient=? AND event_key IN (
                  SELECT CONCAT('due-add-',a.course_id) FROM campus_offering a JOIN campus_offering b
                  ON a.term_id=b.term_id AND a.subject_code=b.subject_code WHERE b.course_id=?)
                """,studentId,courseId);
    }

    public void clearJoinedTickets(String courseId) {
        jdbc.update("""
                DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND event_key IN (
                  SELECT CONCAT('due-add-',a.course_id) FROM campus_offering a JOIN campus_offering b
                  ON a.term_id=b.term_id AND a.subject_code=b.subject_code WHERE b.course_id=?)
                AND recipient IN (SELECT student_id FROM course_member WHERE course_id=?)
                """,courseId,courseId);
        // The exclusive campus lock keeps this set stable through deletion and audit.
        var consumed = jdbc.queryForList("""
                SELECT w.student_id FROM campus_waitlist w JOIN course_member m
                  ON w.course_id=m.course_id AND w.student_id=m.student_id WHERE w.course_id=?
                """, String.class, courseId);
        if (!consumed.isEmpty()) {
            jdbc.update("""
                    DELETE FROM campus_waitlist WHERE course_id=? AND student_id IN (
                        SELECT student_id FROM course_member WHERE course_id=?)
                    """, courseId, courseId);
            for (String student : consumed) history.record(RosterHistory.Action.CANCELLED, courseId, student);
        }
    }

    /** Synchronous to keep removal and promotion atomic without a bean dependency cycle. */
    public void recordDeparture(String courseId, String studentId) {
        if (count("SELECT COUNT(*) FROM academic_request WHERE course_id=? AND actor_id=? AND kind='DEFER' AND open_key IS NOT NULL",
                courseId,studentId)>0) throw conflict("DEFER_PENDING","缓考审批中，请先撤回申请");
        // Old manual additions could leave a ticket behind. Do not promote a departing member back in.
        clearTicket(courseId, studentId);
        jdbc.update("""
                DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND recipient=?
                AND event_key IN (SELECT CONCAT('due-exam-',session_id) FROM campus_session WHERE course_id=?)
                """,studentId,courseId);
        events.publishEvent(new Departure(courseId, studentId));
    }

    public void afterRemoval(String courseId) {
        events.publishEvent(new Vacancy(courseId));
    }

    record Departure(String courseId, String studentId) {}
    record Vacancy(String courseId) {}

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    static ApiException conflict(String code, String message) {
        return ApiException.of(HttpStatus.CONFLICT, code, message);
    }
}
