package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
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
@Transactional(isolation = Isolation.READ_COMMITTED)
public class ReviewController {
    private final JdbcTemplate jdbc;
    private final ResultStore store;
    private final CampusInbox inbox;
    private final TranscriptService transcripts;

    public ReviewController(JdbcTemplate jdbc, ResultStore store, CampusInbox inbox, TranscriptService transcripts) {
        this.jdbc = jdbc;
        this.store = store;
        this.inbox = inbox;
        this.transcripts = transcripts;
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
    record Decision(Boolean approve, String decision, TranscriptService.Impact preview) {}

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

    @PostMapping("/changes")
    public Map<String, String> propose(@RequestBody Proposal body) {
        CurrentUser teacher = AuthContext.requireTeacher();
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
        inbox.notify("ADMIN", null, "有成绩变更申请待审批", tab(kind), "change:" + id);
        return Map.of("id", id);
    }

    record Pending(String sheetId, String studentId, String kind, BigDecimal original, BigDecimal proposed,
                   String requestedBy, String status) {}

    private CurrentUser requireAdmin() {
        CurrentUser admin = AuthContext.require();
        if (!"ADMIN".equals(admin.role().name())) throw AuthContext.forbidden();
        return admin;
    }

    private Pending pending(String id, CurrentUser admin, boolean forUpdate) {
        Pending p = jdbc.query("""
                SELECT scoresheet_id,student_id,kind,original_score,proposed_score,requested_by,status
                FROM result_change WHERE change_id=?
                """ + (forUpdate ? " FOR UPDATE" : ""),
                (rs, i) -> new Pending(rs.getString(1), rs.getString(2), rs.getString(3), rs.getBigDecimal(4),
                rs.getBigDecimal(5), rs.getString(6), rs.getString(7)), id)
                .stream().findFirst().orElseThrow(ResultStore::missing);
        if (admin.userId().equals(p.requestedBy)) throw AuthContext.forbidden();
        if (!"PENDING".equals(p.status)) throw ResultStore.conflict("该申请已审批，请刷新后查看结果");
        return p;
    }

    @GetMapping("/changes/{id}/impact")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public TranscriptService.Impact impact(@PathVariable String id) {
        Pending p = pending(id, requireAdmin(), false);
        return transcripts.impact(id, p.studentId, p.sheetId, p.original, p.proposed);
    }

    @PostMapping("/changes/{id}/decision")
    public Map<String, String> decide(@PathVariable String id, @RequestBody Decision body) {
        CurrentUser admin = requireAdmin();
        if (body.approve == null) throw ValidationEx.field("approve", null, "请选择批准或驳回");
        String decision = ResultStore.note(body.decision);
        store.lock();
        Pending p = pending(id, admin, true);
        Target t = store.target(admin, p.sheetId, p.studentId);
        String status = body.approve ? "APPROVED" : "REJECTED";
        LocalDateTime now = Times.now();
        if (body.approve) {
            if (!java.util.Objects.equals(p.original, t.score())) throw ResultStore.conflict("原分已变化，请驳回后重新申请");
            // Legacy callers can approve without a preview. A supplied preview is a precondition, never a write source.
            if (body.preview != null && !body.preview.equals(
                    transcripts.impact(id, p.studentId, p.sheetId, p.original, p.proposed))) {
                throw ResultStore.conflict("成绩或学分依据已变化，请重新核对审批预览");
            }
            transcripts.archive(t.studentId(), t.termId());
        }
        int updated = jdbc.update("""
                UPDATE result_change SET open_slot=NULL,status=?,decision=?,decided_by=?,decided_at=?,applied_version=?
                WHERE change_id=? AND status='PENDING'
                """, status, decision, admin.userId(), now, body.approve ? t.version() + 1 : null, id);
        if (updated != 1) throw ResultStore.conflict("审批冲突，请刷新");
        if (body.approve) {
            apply(t, p.proposed, admin, now, id);
            transcripts.archive(t.studentId(), t.termId());
            inbox.notify("STUDENT", t.studentId(), "你的成绩已更新，可查阅学期成绩单", "transcript", "approved:" + id);
        }
        inbox.notify("TEACHER", t.owner(), "成绩变更申请已有批复", tab(p.kind), "decision:" + id);
        return Map.of("status", status);
    }

    private void apply(Target t, BigDecimal score, CurrentUser admin, LocalDateTime now, String id) {
        int rows = jdbc.update("""
                UPDATE scoresheet SET version=version+1 WHERE scoresheet_id=? AND version=? AND status='CONFIRMED'
                """, t.sheetId(), t.version());
        if (rows != 1) throw ResultStore.conflict("成绩单已变化，请刷新");
        if (jdbc.queryForObject("SELECT COUNT(*) FROM score WHERE scoresheet_id=? AND student_id=?",
                Integer.class, t.sheetId(), t.studentId()) == 0) {
            jdbc.update("INSERT INTO score(scoresheet_id,student_id,score,updated_at) VALUES(?,?,?,?)",
                    t.sheetId(), t.studentId(), score, now);
        } else {
            jdbc.update("UPDATE score SET score=?,updated_at=? WHERE scoresheet_id=? AND student_id=?",
                    score, now, t.sheetId(), t.studentId());
        }
        int events = jdbc.update("""
                INSERT INTO grade_audit_event(event_id,request_id,action,course_id,course_code,course_name,
                       group_id,class_id,class_name,scoresheet_id,student_id,sno,student_name,actor_id,actor_name,
                       before_score,after_score,from_version,to_version,recorded_at)
                SELECT ?,?,'SCORE_CHANGED',c.course_id,COALESCE(o.subject_code,c.code),c.name,m.group_id,m.joined_class_id,m.joined_class_name,
                       sh.scoresheet_id,s.student_id,s.sno,s.name,?,?,?,?,?,?,?
                """ + ResultStore.MEMBERS + " LEFT JOIN campus_offering o ON o.course_id=c.course_id WHERE sh.scoresheet_id=? AND s.student_id=?",
                ResultStore.id(), id, admin.userId(), admin.name(), t.score(), score, t.version(), t.version() + 1,
                now, t.sheetId(), t.studentId());
        if (events != 1) throw ResultStore.conflict("成绩记录已变化，审批未生效");
    }

    private static String tab(String kind) {
        return "DEFERRED_EXAM".equals(kind) || "MAKEUP".equals(kind) || "RETAKE".equals(kind) ? "attempts" : "reviews";
    }

    private static void checkVersion(Target t, Integer version) {
        if (version == null || version != t.version()) throw ResultStore.conflict("成绩单已变化，请重新核对");
    }
}
