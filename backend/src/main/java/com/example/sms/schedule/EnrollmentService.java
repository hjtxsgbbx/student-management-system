package com.example.sms.schedule;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

import com.example.sms.audit.RosterHistory;
import com.example.sms.audit.RosterHistory.Action;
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
    private static final int TICKETS_PER_RECHECK = 32;
    private final ScheduleStore store;
    private final MemberService members;
    private final EnrollmentGuard guard;
    private final JdbcTemplate jdbc;
    private final CampusInbox inbox;
    private final RosterHistory history;

    EnrollmentService(ScheduleStore store, MemberService members, EnrollmentGuard guard,
                      JdbcTemplate jdbc, CampusInbox inbox, RosterHistory history) {
        this.history = history;
        this.store = store;
        this.members = members;
        this.guard = guard;
        this.jdbc = jdbc;
        this.inbox = inbox;
    }

    record Result(String status, int promoted) {}
    private record Ticket(long id, String studentId, boolean outdated) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result enroll(String courseId, String replaceCourseId, String expectedSourceTeacherId,
                         String expectedTargetTeacherId, OfferingSnapshot snapshot,
                         String expectedRosterVersion, String expectedSourceRosterVersion) {
        String student = AuthContext.requireStudent().userId();
        // Switching changes both rosters. Take the exclusive campus lock before the normal admission
        // locks so we never upgrade a shared lock, and serialize with grade writers on the target row.
        if (replaceCourseId != null) guard.lock();
        guard.lockAdmission(courseId);
        Seats seats = guard.seats(courseId, student, snapshot, expectedRosterVersion);
        if (seats == null) throw EnrollmentGuard.noOffering();
        if (replaceCourseId == null) return applyUnderLock(courseId, student, seats);
        var source = store.switchSources(student, List.of(courseId)).get(courseId);
        if (source == null || !source.courseId().equals(replaceCourseId) || seats.joined()
                || !source.sourceTeacherId().equals(expectedSourceTeacherId)
                || !source.targetTeacherId().equals(expectedTargetTeacherId)) {
            throw conflict("SWITCH_CHANGED", "原班、目标班或授课教师已变化，请刷新后重新确认");
        }
        dropUnderLock(store.course(replaceCourseId), student, expectedSourceRosterVersion);
        // Only a confirmed seat commits the departure, archived leaves, queue changes and notices.
        if (!"ENROLLED".equals(applyUnderLock(courseId, student, seats).status())) {
            throw conflict("SWITCH_UNAVAILABLE", "目标班已满或有候补优先，原班名额和请假已保留");
        }
        // A student queued for both sections must have their target ticket considered first.
        guard.afterRemoval(replaceCourseId);
        return new Result("SWITCHED", 0);
    }

    private Result applyUnderLock(String courseId, String student, Seats seats) {
        if (seats.joined()) return new Result("ENROLLED", 0);
        seats.requireOpen(false);
        seats.requireOrdinary();
        boolean available = seats.used() < seats.limit();
        List<Ticket> waiting = available ? queue(courseId) : List.of();
        if (!waiting.isEmpty()) lockApplicants(waiting, student);
        Eligibility applicant = check(courseId, student, seats.policy());
        if (applicant.reason != null) throw conflict("ENROLLMENT_BLOCKED", applicant.reason);
        // Re-applying after an unsuccessful promotion creates a fresh ticket at the tail.
        if (seats.blocked()) guard.clearTicket(courseId, student);
        if (available && waiting.isEmpty()) {
            // No older ticket can appear while we own the course row.
            members.admitUnderLock(courseId, student, applicant.classId, Action.JOINED);
            return new Result("ENROLLED", 0);
        }
        if (!seats.queued() || seats.blocked()) {
            queueUnderLock(courseId, student);
        }
        if (!available) return new Result("WAITING", 0);
        promote(courseId, seats, student);
        return new Result(store.member(courseId, student) ? "ENROLLED" : "WAITING", 0);
    }

    void queueUnderLock(String courseId, String student) {
        jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES(?,?,?)",
                courseId, student, Times.now());
        history.record(Action.QUEUED, courseId, student);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result withdraw(String courseId, boolean waitlist, String expectedRosterVersion) {
        String student = AuthContext.requireStudent().userId();
        guard.lock();
        var c = store.course(courseId);
        // Cancelling a stale waitlist entry must never withdraw an already promoted student.
        if (waitlist) {
            history.verifyRemoval(courseId, student, expectedRosterVersion, true);
            if (jdbc.update("DELETE FROM campus_waitlist WHERE course_id=? AND student_id=?", courseId, student) == 0) {
                throw conflict("WAITLIST_CHANGED", "候补状态已变化，请刷新查看");
            }
            guard.cancelDeadline(courseId,student);
            history.record(Action.CANCELLED, courseId, student);
            return new Result("CANCELLED", 0);
        }
        dropUnderLock(c, student, expectedRosterVersion);
        guard.afterRemoval(c.id());
        return new Result("WITHDRAWN", 0);
    }

    private void dropUnderLock(ScheduleStore.Course c, String student, String expectedRosterVersion) {
        LocalDate today = LocalDate.now();
        if (today.isAfter(c.ends())) throw conflict("TERM_CLOSED", "学期已结束，不能再退课");
        if (today.isAfter(c.dropCloses())) throw conflict("DROP_CLOSED", "已过退课截止日期");
        if (c.opens() != null && today.isBefore(c.opens())) throw conflict("DROP_NOT_OPEN", "尚未开放自助退课");
        try {
            members.departUnderLock(c.teacherId(), c.id(), student, expectedRosterVersion);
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

    /** Each scheduled course gets its own transaction. Re-read the window and seats after waiting for the lock. */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public void recheckOpening(String courseId) {
        guard.lockAdmission(courseId);
        Seats seats = guard.seats(courseId, "");
        if (seats == null || seats.opens() == null || !seats.open(LocalDate.now()) || seats.used() >= seats.limit()) return;
        List<Ticket> waiting = queue(courseId, TICKETS_PER_RECHECK);
        lockApplicants(waiting, null);
        promote(courseId, seats, null, waiting);
    }

    private void lockApplicants(List<Ticket> waiting, String applicant) {
        // Two courses can have the same students queued in opposite order. Lock by ID, serve by ticket.
        var applicants = new TreeSet<String>();
        if (applicant != null) applicants.add(applicant);
        for (Ticket entry : waiting) applicants.add(entry.studentId());
        for (String id : applicants) {
            jdbc.queryForList("SELECT student_id FROM student WHERE student_id=? FOR UPDATE", String.class, id);
        }
    }

    private List<Ticket> queue(String courseId) {
        return queue(courseId, Integer.MAX_VALUE);
    }

    private List<Ticket> queue(String courseId, int limit) {
        return jdbc.query("""
                SELECT w.ticket,w.student_id,(s.student_id IS NULL OR w.queued_at<s.created_at)
                FROM campus_waitlist w LEFT JOIN student s ON s.student_id=w.student_id
                WHERE w.course_id=? AND w.blocked_reason IS NULL ORDER BY w.ticket LIMIT ?
                """, (rs, i) -> new Ticket(rs.getLong(1), rs.getString(2), rs.getBoolean(3)), courseId, limit);
    }

    private int promote(String courseId, Seats seats, String applicant) {
        return promote(courseId, seats, applicant, null);
    }

    private int promote(String courseId, Seats seats, String applicant, List<Ticket> lockedQueue) {
        if (seats == null || !seats.open(LocalDate.now())) return 0;
        int places = seats.limit() - seats.used();
        if (places <= 0) return 0;
        int promoted = 0;
        for (Ticket entry : lockedQueue != null ? lockedQueue : queue(courseId)) {
            if (promoted >= places) break;
            String student = entry.studentId();
            // An older installation may have reassigned a deleted student's ID. Never notify its new owner.
            if (entry.outdated()) {
                jdbc.update("UPDATE campus_waitlist SET blocked_reason=? WHERE ticket=?",
                        "历史候补身份无法核实，请撤销后重新申请", entry.id());
                history.record(Action.BLOCKED, courseId, student);
                continue;
            }
            if (store.member(courseId, student)) {
                jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
                history.record(Action.CANCELLED, courseId, student);
                continue;
            }
            Eligibility candidate = check(courseId, student, seats.policy());
            if (candidate.reason != null) {
                jdbc.update("UPDATE campus_waitlist SET blocked_reason=? WHERE ticket=?", candidate.reason, entry.id());
                history.record(Action.BLOCKED, courseId, student);
                guard.cancelDeadline(courseId,student);
                inbox.notify("STUDENT", student, "候补未成功，请查看选课页的原因", "enroll", "wait-fail-" + entry.id());
                continue;
            }
            members.admitUnderLock(courseId, student, candidate.classId, Action.PROMOTED);
            jdbc.update("DELETE FROM campus_waitlist WHERE ticket=?", entry.id());
            if (!student.equals(applicant)) {
                inbox.notify("STUDENT", student, "候补已转为正式选课，请核对课表", "enroll", "wait-ok-" + entry.id());
            }
            promoted++;
        }
        return promoted;
    }

    record Eligibility(String classId, String reason) {}

    Eligibility check(String courseId, String student, boolean hasPolicy) {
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
        if (row.reason != null) return row;
        String clash = hasPolicy ? guard.clash(courseId, student) : guard.rawClash(courseId, student);
        return new Eligibility(row.classId, clash);
    }
}
