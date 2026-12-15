package com.example.sms.schedule;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

import com.example.sms.auth.AuthContext;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.schedule.ScheduleStore.Course;
import com.example.sms.workspace.MemberService;
import java.time.LocalDate;
import java.util.List;
import java.util.TreeSet;
import org.springframework.context.event.EventListener;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
class EnrollmentService {
    private final ScheduleStore store;
    private final MemberService members;
    private final EnrollmentGuard guard;
    private final JdbcTemplate jdbc;
    private final CampusInbox inbox;

    EnrollmentService(ScheduleStore store, MemberService members, EnrollmentGuard guard,
                      JdbcTemplate jdbc, CampusInbox inbox) {
        this.store = store;
        this.members = members;
        this.guard = guard;
        this.jdbc = jdbc;
        this.inbox = inbox;
    }

    record Result(String status, int promoted) {}
    private record Ticket(long id, String studentId) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result enroll(String courseId) {
        String student = AuthContext.requireStudent().userId();
        guard.lockAdmission(courseId);
        Course c = store.course(courseId);
        if (store.member(courseId, student)) return new Result("ENROLLED", 0);
        if (expired(c)) throw conflict("TERM_CLOSED", "学期已结束，不能再选课");
        var seats = guard.seats(courseId);
        boolean available = seats.used() < seats.limit();
        List<Ticket> waiting = available ? queue(courseId) : List.of();
        if (!waiting.isEmpty()) {
            // A newly available seat can trigger several promotions. Two courses can
            // have the same students queued in opposite order. Lock by ID, serve by ticket.
            var applicants = new TreeSet<String>();
            applicants.add(student);
            for (Ticket entry : waiting) applicants.add(entry.studentId());
            for (String id : applicants) {
                jdbc.queryForList("SELECT student_id FROM student WHERE student_id=? FOR UPDATE", String.class, id);
            }
        }
        String reason = ineligible(c, student);
        if (reason != null) throw conflict("ENROLLMENT_BLOCKED", reason);
        // Re-applying after an unsuccessful promotion creates a fresh ticket at the tail.
        jdbc.update("DELETE FROM campus_waitlist WHERE course_id=? AND student_id=? AND blocked_reason IS NOT NULL",
                courseId, student);
        if (available && waiting.isEmpty()) {
            // No older ticket can appear while we own the course row.
            members.addOneUnderLock(c.teacherId(), courseId, student);
            return new Result("ENROLLED", 0);
        }
        if (jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id=? AND student_id=?",
                Integer.class, courseId, student) == 0) {
            jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES(?,?,?)",
                    courseId, student, Times.now());
        }
        if (!available) return new Result("WAITING", 0);
        promote(c, student);
        return new Result(store.member(courseId, student) ? "ENROLLED" : "WAITING", 0);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result withdraw(String courseId, boolean waitlist) {
        String student = AuthContext.requireStudent().userId();
        guard.lock();
        Course c = store.course(courseId);
        // Cancelling a stale waitlist entry must never withdraw an already promoted student.
        if (waitlist) {
            if (jdbc.update("DELETE FROM campus_waitlist WHERE course_id=? AND student_id=?", courseId, student) == 0) {
                throw conflict("WAITLIST_CHANGED", "候补状态已变化，请刷新查看");
            }
            return new Result("CANCELLED", 0);
        }
        if (expired(c)) throw conflict("TERM_CLOSED", "学期已结束，不能再退课");
        try {
            members.removeMember(c.teacherId(), courseId, student);
        } catch (ApiException ex) {
            // The teacher workflow can return an unpublished score in its error details.
            if ("HAS_COMPONENTS".equals(ex.getError())) {
                throw conflict("HAS_COMPONENTS", "已有分项成绩或考核状态，请联系任课教师");
            }
            if ("HAS_DRAFT_SCORE".equals(ex.getError()) || "SHEET_LOCKED".equals(ex.getError())) {
                throw conflict(ex.getError(), "课程已录分或已确认，不能自行退课，请联系任课教师");
            }
            throw ex;
        }
        return new Result("WITHDRAWN", 0);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result retry(String courseId) {
        guard.lock();
        Course c = store.managed(courseId);
        if (expired(c)) throw conflict("TERM_CLOSED", "学期已结束，不能递补");
        return new Result("CHECKED", promote(c, null));
    }

    @EventListener
    public void onRemoval(EnrollmentGuard.Vacancy event) {
        String courseId = event.courseId();
        if (jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL",
                Integer.class, courseId) > 0) {
            promote(store.course(courseId), null);
        }
    }

    private List<Ticket> queue(String courseId) {
        return jdbc.query("""
                SELECT ticket, student_id FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL
                ORDER BY ticket
                """, (rs, i) -> new Ticket(rs.getLong(1), rs.getString(2)), courseId);
    }

    private int promote(Course c, String applicant) {
        if (expired(c)) return 0;
        var seats = guard.seats(c.id());
        int places = seats.limit() - seats.used();
        if (places <= 0) return 0;
        int promoted = 0;
        for (Ticket entry : queue(c.id())) {
            if (promoted >= places) break;
            String student = entry.studentId();
            if (store.member(c.id(), student)) {
                jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
                continue;
            }
            String reason = ineligible(c, student);
            if (reason != null) {
                jdbc.update("UPDATE campus_waitlist SET blocked_reason=? WHERE ticket=?", reason, entry.id());
                inbox.notify("STUDENT", student, "候补未成功，请查看选课页的原因", "enroll", "wait-fail-" + entry.id());
                continue;
            }
            members.addOneUnderLock(c.teacherId(), c.id(), student);
            jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
            if (!student.equals(applicant)) {
                inbox.notify("STUDENT", student, "候补已转为正式选课，请核对课表", "enroll", "wait-ok-" + entry.id());
            }
            promoted++;
        }
        return promoted;
    }

    private boolean expired(Course c) {
        return c.ends().isBefore(LocalDate.now());
    }

    private String ineligible(Course c, String student) {
        var classes = jdbc.queryForList("""
                SELECT s.class_id FROM student s WHERE s.student_id=?
                AND EXISTS (SELECT 1 FROM school_class a WHERE a.class_id=s.class_id) FOR UPDATE
                """, String.class, student);
        if (classes.isEmpty()) return "请先联系教务确认所在班级";
        var sheets = jdbc.queryForList("""
                SELECT s.status FROM scoresheet s JOIN course_group g ON g.group_id=s.group_id
                WHERE g.course_id=? AND g.class_id=? FOR UPDATE
                """, String.class, c.id(), classes.get(0));
        if (sheets.contains("CONFIRMED")) return "该班成绩单已确认，不能再自行加入";
        return guard.clash(c.id(), student);
    }
}
