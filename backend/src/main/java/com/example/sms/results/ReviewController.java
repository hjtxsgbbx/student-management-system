package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.TeachingPolicy;
import com.example.sms.results.ResultStore.Target;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/results")
public class ReviewController {
    private final JdbcTemplate jdbc;
    private final ResultStore store;
    private final CampusInbox inbox;
    private final ResultDecisionService decisions;
    private final TeachingPolicy teachingPolicy;

    public ReviewController(JdbcTemplate jdbc, ResultStore store, CampusInbox inbox, ResultDecisionService decisions,
                            TeachingPolicy teachingPolicy) {
        this.jdbc = jdbc;
        this.teachingPolicy = teachingPolicy;
        this.store = store;
        this.inbox = inbox;
        this.decisions = decisions;
    }

    record Review(String id, String sheetId, String studentId, BigDecimal original, String question,
                  OffsetDateTime requestedAt, String reply, String repliedBy, OffsetDateTime repliedAt) {}
    record Change(String id, String sheetId, String studentId, String kind, BigDecimal original, BigDecimal proposed,
                  String reason, String requestedBy, OffsetDateTime requestedAt, String status, String decision,
                  String decidedBy, OffsetDateTime decidedAt, Integer appliedVersion) {}
    record Records(List<ResultStore.Grade> grades, List<Review> reviews, List<Change> changes) {}

    @GetMapping("/records")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Records records() {
        CurrentUser actor = AuthContext.require();
        var scope = store.scope(actor);
        List<Review> reviews = jdbc.query("""
                SELECT r.review_id,r.scoresheet_id,r.student_id,r.original_score,r.question,r.requested_at,
                       r.reply,r.replied_by,r.replied_at
                """ + ResultStore.MEMBERS + """
                JOIN result_review r ON r.scoresheet_id=sh.scoresheet_id AND r.student_id=m.student_id
                WHERE sh.status='CONFIRMED' AND """ + " " + scope.clause() + " ORDER BY r.requested_at DESC",
                (rs, i) -> new Review(rs.getString(1), rs.getString(2), rs.getString(3), rs.getBigDecimal(4),
                        rs.getString(5), Times.of(rs.getObject(6, LocalDateTime.class)), rs.getString(7),
                        rs.getString(8), Times.of(rs.getObject(9, LocalDateTime.class))), scope.params());
        List<Change> changes = jdbc.query("""
                SELECT d.change_id,d.scoresheet_id,d.student_id,d.kind,d.original_score,d.proposed_score,
                       d.reason,d.requested_by,d.requested_at,d.status,d.decision,d.decided_by,d.decided_at,d.applied_version
                """ + ResultStore.MEMBERS + """
                JOIN result_change d ON d.scoresheet_id=sh.scoresheet_id AND d.student_id=m.student_id
                WHERE sh.status='CONFIRMED' AND """ + " " + scope.clause()
                + (actor.isStudent() ? " AND d.status='APPROVED'" : "") + " ORDER BY d.requested_at DESC",
                (rs, i) -> new Change(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                        rs.getBigDecimal(5), rs.getBigDecimal(6), rs.getString(7), rs.getString(8),
                        Times.of(rs.getObject(9, LocalDateTime.class)), rs.getString(10),
                        rs.getString(11), rs.getString(12), Times.of(rs.getObject(13, LocalDateTime.class)),
                        rs.getObject(14, Integer.class)), scope.params());
        return new Records(store.grades(actor, false), reviews, changes);
    }

    record Question(String sheetId, String studentId, Integer version, String question) {}
    record Answer(String reply) {}
    record Proposal(String sheetId, String studentId, Integer version, String kind, BigDecimal score, String reason) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    @PostMapping("/reviews")
    public Map<String, String> ask(@RequestBody Question body) {
        CurrentUser student = AuthContext.requireStudent();
        if (body.studentId != null && !student.userId().equals(body.studentId)) throw AuthContext.forbidden();
        store.lock();
        Target t = store.target(student, body.sheetId, student.userId());
        checkVersion(t, body.version);
        if (t.score() == null) throw ResultStore.conflict("只有已公布的本人分数可以申请复核");
        String id = ResultStore.id();
        try {
            jdbc.update("""
                    INSERT INTO result_review(review_id,scoresheet_id,student_id,original_score,question,requested_at,open_slot)
                    VALUES(?,?,?,?,?,?,1)
                    """, id, t.sheetId(), t.studentId(), t.score(), ResultStore.note(body.question), Times.now());
        } catch (DuplicateKeyException ex) {
            throw ResultStore.conflict("这条成绩已有待答复的申请");
        }
        inbox.notify("TEACHER", t.owner(), "有新的成绩复核申请待答复", "reviews", "review:" + id);
        return Map.of("id", id);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    @PostMapping("/reviews/{id}/reply")
    public Map<String, String> answer(@PathVariable String id, @RequestBody Answer body) {
        CurrentUser teacher = AuthContext.requireTeacher();
        store.lock();
        var application = jdbc.query("SELECT scoresheet_id,student_id FROM result_review WHERE review_id=?",
                (rs, i) -> new String[]{rs.getString(1), rs.getString(2)}, id)
                .stream().findFirst().orElseThrow(ResultStore::missing);
        Target t = store.target(teacher, application[0], application[1]);
        int rows = jdbc.update("""
                UPDATE result_review SET open_slot=NULL,reply=?,replied_by=?,replied_at=?
                WHERE review_id=? AND open_slot=1
                """, ResultStore.note(body.reply), teacher.userId(), Times.now(), id);
        if (rows != 1) throw ResultStore.conflict("该申请已经答复");
        inbox.notify("STUDENT", t.studentId(), "成绩复核已有教师答复", "reviews", "reply:" + id);
        return Map.of("status", "REPLIED");
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    @PostMapping("/changes")
    public Map<String, String> propose(@RequestBody Proposal body) {
        CurrentUser teacher = AuthContext.requireTeacher();
        teachingPolicy.requirePublishedChange();
        store.lock();
        Target t = store.target(teacher, body.sheetId, body.studentId);
        checkVersion(t, body.version);
        ResultStore.checkScore(body.score);
        if (body.score == null) throw ValidationEx.field("score", null, "请填写申请分数");
        boolean missed = t.score() == null && ("ABSENT".equals(t.examState()) || "DEFERRED".equals(t.examState()));
        boolean failed = t.score() != null && t.score().compareTo(BigDecimal.valueOf(60)) < 0;
        // Legacy clients submit MAKEUP for an approved deferral. It is still the first sitting.
        String kind = missed && "DEFERRED".equals(t.examState()) && "MAKEUP".equals(body.kind)
                ? "DEFERRED_EXAM" : body.kind;
        boolean allowed = switch (kind == null ? "" : kind) {
            case "DEFERRED_EXAM" -> missed && "DEFERRED".equals(t.examState());
            case "CORRECTION" -> t.score() != null && t.score().compareTo(body.score) != 0;
            case "SUPPLEMENT" -> t.score() == null && !missed;
            case "MAKEUP" -> failed || missed;
            case "RETAKE" -> failed;
            default -> false;
        };
        if (!allowed) throw ResultStore.conflict("申请类型与现有成绩不符，或更正分数未改变");
        String id = ResultStore.id();
        try {
            jdbc.update("""
                    INSERT INTO result_change(change_id,scoresheet_id,student_id,kind,original_score,proposed_score,
                        reason,requested_by,requested_at,status,open_slot)
                    VALUES(?,?,?,?,?,?,?,?,?,'PENDING',1)
                    """, id, t.sheetId(), t.studentId(), kind, t.score(), body.score, ResultStore.note(body.reason),
                    teacher.userId(), Times.now());
        } catch (DuplicateKeyException ex) {
            throw ResultStore.conflict("已有一项待审批的变更，请等待教务处理");
        }
        inbox.notify("ADMIN", null, "有成绩变更申请待审批", ResultDecisionService.tab(kind), "change:" + id);
        return Map.of("id", id);
    }

    @GetMapping("/changes/{id}/impact")
    public TranscriptService.Impact impact(@PathVariable String id) {
        return decisions.impact(id);
    }

    @PostMapping("/changes/{id}/decision")
    public Map<String, String> decide(@PathVariable String id, @RequestBody ResultDecisionService.Decision body) {
        return decisions.decide(id, body);
    }

    private static void checkVersion(Target t, Integer version) {
        if (version == null || version != t.version()) throw ResultStore.conflict("成绩单已变化，请重新核对");
    }
}
