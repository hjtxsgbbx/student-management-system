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
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** Keep preview validation, score updates, snapshots, audit and notices in one transaction. */
@Service
public class ResultDecisionService {
    private final JdbcTemplate jdbc;
    private final ResultStore store;
    private final CampusInbox inbox;
    private final TranscriptService transcripts;
    private final TeachingPolicy teachingPolicy;

    ResultDecisionService(JdbcTemplate jdbc, ResultStore store, CampusInbox inbox, TranscriptService transcripts,
                          TeachingPolicy teachingPolicy) {
        this.jdbc = jdbc;
        this.teachingPolicy = teachingPolicy;
        this.store = store;
        this.inbox = inbox;
        this.transcripts = transcripts;
    }

    public record Decision(Boolean approve, String decision, TranscriptService.Impact preview) {}

    private record Pending(String sheetId, String studentId, String kind, BigDecimal original, BigDecimal proposed,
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

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public TranscriptService.Impact impact(String id) {
        Pending p = pending(id, requireAdmin(), false);
        return transcripts.impact(id, p.studentId, p.sheetId, p.original, p.proposed);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, String> decide(String id, Decision body) {
        CurrentUser admin = requireAdmin();
        if (body.approve == null) throw ValidationEx.field("approve", null, "请选择批准或驳回");
        if (body.approve) teachingPolicy.requirePublishedChange();
        String decision = ResultStore.note(body.decision);
        store.lock();
        Pending p = pending(id, admin, true);
        Target t = store.target(admin, p.sheetId, p.studentId);
        String status = body.approve ? "APPROVED" : "REJECTED";
        LocalDateTime now = Times.now();
        if (body.approve) {
            if (!java.util.Objects.equals(p.original, t.score())) throw ResultStore.conflict("原分已变化，请驳回后重新申请");
            if (body.preview == null) {
                throw ResultStore.conflict("批准前请先获取并核对最新审批预览，提交时需附带 preview");
            }
            // A preview is a precondition only. Write the proposal read under the lock.
            if (!body.preview.equals(transcripts.impact(id, p.studentId, p.sheetId, p.original, p.proposed))) {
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

    static String tab(String kind) {
        return "DEFERRED_EXAM".equals(kind) || "MAKEUP".equals(kind) || "RETAKE".equals(kind) ? "attempts" : "reviews";
    }
}
