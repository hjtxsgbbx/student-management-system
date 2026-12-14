package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.results.ResultPublication.ComponentRow;
import com.example.sms.results.ResultPublication.Weights;
import com.example.sms.workspace.ScoresheetService;
import com.example.sms.workspace.dto.SaveScoresRequest;
import com.example.sms.workspace.dto.ScoreInput;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/results/weights")
public class ComponentController {
    private final JdbcTemplate jdbc;
    private final ResultStore store;
    private final ScoresheetService sheets;

    public ComponentController(JdbcTemplate jdbc, ResultStore store, ScoresheetService sheets) {
        this.jdbc = jdbc;
        this.store = store;
        this.sheets = sheets;
    }

    @GetMapping
    public List<ResultStore.Grade> list() {
        var actor = AuthContext.require();
        return store.grades(actor, actor.isTeacher());
    }

    record Draft(Integer version, Percentages weights, List<ComponentRow> rows) {}
    record Percentages(BigDecimal practice, BigDecimal routine, BigDecimal exam) {
        Weights checked() {
            Weights weights = new Weights(percent(practice), percent(routine), percent(exam));
            weights.validate();
            return weights;
        }

        private Integer percent(BigDecimal value) {
            if (value == null || value.signum() < 0 || value.compareTo(BigDecimal.valueOf(100)) > 0
                    || value.stripTrailingZeros().scale() > 0) return null;
            return value.intValueExact();
        }
    }
    record Sheet(String id, String course, String group, String owner, String status, int version) {}

    @PutMapping("/{sheetId}")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> save(@PathVariable String sheetId, @RequestBody Draft body) {
        String teacher = AuthContext.requireTeacher().userId();
        store.lock();
        store.lockCourse(sheetId);
        Sheet sheet = jdbc.query("""
                SELECT sh.scoresheet_id,c.course_id,sh.group_id,c.owner_teacher_id,sh.status,sh.version
                FROM scoresheet sh JOIN course c ON c.course_id=sh.course_id
                WHERE sh.scoresheet_id=? FOR UPDATE
                """, (rs, i) -> new Sheet(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                rs.getString(5), rs.getInt(6)), sheetId).stream().findFirst().orElseThrow(ResultStore::missing);
        if (!teacher.equals(sheet.owner)) throw AuthContext.forbidden();
        if (!"DRAFT".equals(sheet.status)) throw ResultStore.conflict("成绩已公布，请发起更正申请");
        if (body.version == null || body.version != sheet.version) {
            throw ResultStore.conflict("成绩单已更新，请刷新核对后再保存");
        }
        if (body.weights == null || body.rows == null || body.rows.isEmpty()) {
            throw ValidationEx.field("rows", null, "请填写分项权重和全部学生记录");
        }
        Weights weights = body.weights.checked();
        Set<String> expected = new HashSet<>(jdbc.queryForList("""
                SELECT student_id FROM course_member WHERE course_id=? AND group_id=?
                """, String.class, sheet.course, sheet.group));
        List<ScoreInput> totals = new ArrayList<>();
        for (ComponentRow row : body.rows) {
            if (row == null || !expected.remove(row.studentId())) throw rosterChanged();
            ResultStore.checkScore(row.practice());
            ResultStore.checkScore(row.routine());
            ResultStore.checkScore(row.exam());
            totals.add(new ScoreInput(row.studentId(), row.total(weights)));
        }
        if (!expected.isEmpty()) throw rosterChanged();

        // Saving the derived totals through the existing path preserves optimistic locking and the audit trail.
        var saved = sheets.saveComponentTotals(teacher, sheet.course, sheet.group, new SaveScoresRequest(body.version, totals));
        jdbc.update("DELETE FROM result_component WHERE scoresheet_id=?", sheet.id);
        jdbc.update("DELETE FROM result_scheme WHERE scoresheet_id=?", sheet.id);
        jdbc.update("""
                INSERT INTO result_scheme(scoresheet_id,practice_pct,routine_pct,exam_pct,revision,saved_by,saved_at)
                VALUES(?,?,?,?,?,?,?)
                """, sheet.id, weights.practice(), weights.routine(), weights.exam(), sheet.version + 1, teacher, Times.now());
        jdbc.batchUpdate("""
                INSERT INTO result_component(scoresheet_id,student_id,exam_state,practice_score,routine_score,exam_score)
                VALUES(?,?,?,?,?,?)
                """, body.rows.stream().map(row -> new Object[]{sheet.id, row.studentId(), row.examState(),
                row.practice(), row.routine(), row.exam()}).toList());
        return saved;
    }

    private RuntimeException rosterChanged() {
        return ResultStore.conflict("成员名单有变化或重复，请重新加载本班名单");
    }
}
