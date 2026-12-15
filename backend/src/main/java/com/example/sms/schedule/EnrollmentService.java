package com.example.sms.schedule;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

import com.example.sms.auth.AuthContext;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.schedule.EnrollmentGuard.Seats;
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
        Seats seats = guard.seats(courseId, student);
        if (seats == null) throw EnrollmentGuard.noOffering();
        if (seats.joined()) return new Result("ENROLLED", 0);
        seats.requireOpen(false);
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
        Eligibility applicant = check(courseId, student);
        if (applicant.reason != null) throw conflict("ENROLLMENT_BLOCKED", applicant.reason);
        // Re-applying after an unsuccessful promotion creates a fresh ticket at the tail.
        if (seats.blocked()) guard.clearTicket(courseId, student);
        if (available && waiting.isEmpty()) {
            // No older ticket can appear while we own the course row.
            members.admitUnderLock(courseId, student, applicant.classId);
            return new Result("ENROLLED", 0);
        }
        if (!seats.queued() || seats.blocked()) {
            jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES(?,?,?)",
                    courseId, student, Times.now());
        }
        if (!available) return new Result("WAITING", 0);
        promote(courseId, seats, student);
        return new Result(store.member(courseId, student) ? "ENROLLED" : "WAITING", 0);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result withdraw(String courseId, boolean waitlist) {
        String student = AuthContext.requireStudent().userId();
        guard.lock();
        var c = store.course(courseId);
        // Cancelling a stale waitlist entry must never withdraw an already promoted student.
        if (waitlist) {
            if (jdbc.update("DELETE FROM campus_waitlist WHERE course_id=? AND student_id=?", courseId, student) == 0) {
                throw conflict("WAITLIST_CHANGED", "候补状态已变化，请刷新查看");
            }
            return new Result("CANCELLED", 0);
        }
        LocalDate today = LocalDate.now();
        if (today.isAfter(c.ends())) throw conflict("TERM_CLOSED", "学期已结束，不能再退课");
        if (today.isAfter(c.dropCloses())) throw conflict("DROP_CLOSED", "已过退课截止日期");
        if (c.opens() != null && today.isBefore(c.opens())) throw conflict("DROP_NOT_OPEN", "尚未开放自助退课");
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
        store.managed(courseId);
        Seats seats = guard.seats(courseId, "");
        seats.requireOpen(false);
        return new Result("CHECKED", promote(courseId, seats, null));
    }

    @EventListener
    public void onRemoval(EnrollmentGuard.Vacancy event) {
        String courseId = event.courseId();
        if (jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL",
                Integer.class, courseId) > 0) {
            promote(courseId, guard.seats(courseId, ""), null);
        }
    }

    private List<Ticket> queue(String courseId) {
        return jdbc.query("""
                SELECT ticket, student_id FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL
                ORDER BY ticket
                """, (rs, i) -> new Ticket(rs.getLong(1), rs.getString(2)), courseId);
    }

    private int promote(String courseId, Seats seats, String applicant) {
        if (seats == null || !seats.open(LocalDate.now())) return 0;
        int places = seats.limit() - seats.used();
        if (places <= 0) return 0;
        int promoted = 0;
        for (Ticket entry : queue(courseId)) {
            if (promoted >= places) break;
            String student = entry.studentId();
            if (store.member(courseId, student)) {
                jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
                continue;
            }
            Eligibility candidate = check(courseId, student);
            if (candidate.reason != null) {
                jdbc.update("UPDATE campus_waitlist SET blocked_reason=? WHERE ticket=?", candidate.reason, entry.id());
                inbox.notify("STUDENT", student, "候补未成功，请查看选课页的原因", "enroll", "wait-fail-" + entry.id());
                continue;
            }
            members.admitUnderLock(courseId, student, candidate.classId);
            jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
            if (!student.equals(applicant)) {
                inbox.notify("STUDENT", student, "候补已转为正式选课，请核对课表", "enroll", "wait-ok-" + entry.id());
            }
            promoted++;
        }
        return promoted;
    }

    private record Eligibility(String classId, String reason) {}

    private Eligibility check(String courseId, String student) {
        var row = jdbc.query("""
                SELECT s.class_id, sh.status FROM student s
                LEFT JOIN course_group g ON g.class_id=s.class_id AND g.course_id=?
                LEFT JOIN scoresheet sh ON sh.group_id=g.group_id
                WHERE s.student_id=?
                AND EXISTS (SELECT 1 FROM school_class a WHERE a.class_id=s.class_id) FOR UPDATE
                """, (rs, n) -> new Eligibility(rs.getString(1),
                        "CONFIRMED".equals(rs.getString(2)) ? "该班成绩单已确认，不能再自行加入" : null),
                courseId, student).stream().findFirst().orElse(new Eligibility(null, "请先联系教务确认所在班级"));
        // Run after acquiring the student row, so a parallel admission that just committed is visible.
        return row.reason == null ? new Eligibility(row.classId, guard.clash(courseId, student)) : row;
    }
}
