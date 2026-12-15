package com.example.sms.schedule;

import com.example.sms.common.ApiException;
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

    public EnrollmentGuard(JdbcTemplate jdbc, ApplicationEventPublisher events,
                           @Value("${spring.datasource.driver-class-name}") String driver) {
        this.jdbc = jdbc;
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
        // A missing course is translated to NO_OFFERING by ScheduleStore.course().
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

    record Seats(int limit, int used) {}

    Seats seats(String courseId) {
        return jdbc.query("""
                SELECT o.capacity,
                  (SELECT MIN(r.capacity) FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
                   WHERE s.course_id=o.course_id) AS room_limit,
                  (SELECT COUNT(*) FROM course_member m WHERE m.course_id=o.course_id) AS used_count
                FROM campus_offering o WHERE o.course_id=?
                """, (rs, n) -> {
            int capacity = rs.getInt("capacity");
            Integer room = rs.getObject("room_limit", Integer.class);
            return new Seats(room == null ? capacity : Math.min(room, capacity), rs.getInt("used_count"));
        }, courseId).stream().findFirst().orElse(null);
    }

    public void checkAdd(String courseId, List<String> studentIds) {
        if (studentIds.isEmpty()) return;
        Seats seats = seats(courseId);
        if (seats == null) return; // Historical courses have no elective seat limit.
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

    String clash(String courseId, String studentId) {
        if (count("""
                SELECT COUNT(*) FROM campus_offering a
                JOIN campus_offering b ON a.term_id=b.term_id AND a.subject_code=b.subject_code
                JOIN course_member m ON m.course_id=b.course_id
                WHERE a.course_id=? AND b.course_id<>a.course_id AND m.student_id=?
                """, courseId, studentId) > 0) {
            return "同一学期已选同代码课程";
        }
        if (count("""
                SELECT COUNT(*) FROM campus_session a
                JOIN campus_session b ON a.session_date=b.session_date AND a.starts_at<b.ends_at AND a.ends_at>b.starts_at
                JOIN course_member m ON m.course_id=b.course_id
                WHERE a.course_id=? AND b.course_id<>a.course_id AND m.student_id=?
                """, courseId, studentId) > 0) {
            return "与已选课程的上课或考试时间冲突";
        }
        return null;
    }

    /** Synchronous to keep removal and promotion atomic without a bean dependency cycle. */
    public void afterRemoval(String courseId) {
        events.publishEvent(new Vacancy(courseId));
    }

    record Vacancy(String courseId) {}

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    static ApiException conflict(String code, String message) {
        return ApiException.of(HttpStatus.CONFLICT, code, message);
    }
}
