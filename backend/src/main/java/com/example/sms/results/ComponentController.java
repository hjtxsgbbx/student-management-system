package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.results.ResultPublication.ComponentRow;
import com.example.sms.results.ResultPublication.Weights;
import com.example.sms.workspace.ScoresheetService;
import com.example.sms.workspace.dto.SaveScoresRequest;
import com.example.sms.workspace.dto.ScoreInput;
import com.fasterxml.jackson.annotation.JsonSetter;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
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

    record Draft(Integer version, Percentages weights, List<ComponentInput> rows) {}

    // Only an explicit JSON null clears a mark. Keep decimal tokens as text, as in ScoreInput.
    static final class ComponentInput {
        public String studentId;
        public String examState;
        private final Map<String, String> marks = new HashMap<>();

        @JsonSetter("practice") void practice(String value) { marks.put("practice", value); }
        @JsonSetter("routine") void routine(String value) { marks.put("routine", value); }
        @JsonSetter("exam") void exam(String value) { marks.put("exam", value); }

        ComponentRow checked(ComponentRow saved, Weights weights) {
            boolean regular = "REGULAR".equals(examState);
            return new ComponentRow(studentId, examState,
                    mark("practice", saved.practice() != null || regular && weights.practice() > 0),
                    mark("routine", saved.routine() != null || regular && weights.routine() > 0),
                    mark("exam", saved.exam() != null || regular && weights.exam() > 0));
        }

        private BigDecimal mark(String field, boolean required) {
            if (required && !marks.containsKey(field)) {
                throw ValidationEx.field(field, studentId, "分项成绩字段缺失，如需清空请显式提交 null");
            }
            String value = marks.get(field);
            if (value == null) return null;
            try {
                BigDecimal score = new BigDecimal(value.trim());
                ResultStore.checkScore(score);
                return score;
            } catch (NumberFormatException e) {
                throw ValidationEx.field(field, studentId, "请填写有效分数，如需清空请显式提交 null");
            }
        }
    }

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
        Map<String, ComponentRow> expected = new HashMap<>();
        jdbc.query("""
                SELECT m.student_id,rc.exam_state,rc.practice_score,rc.routine_score,rc.exam_score
                FROM course_member m LEFT JOIN result_component rc
                    ON rc.scoresheet_id=? AND rc.student_id=m.student_id
                WHERE m.course_id=? AND m.group_id=?
                """, rs -> {
            String id = rs.getString(1);
            expected.put(id, new ComponentRow(id, rs.getString(2), rs.getBigDecimal(3),
                    rs.getBigDecimal(4), rs.getBigDecimal(5)));
        }, sheet.id, sheet.course, sheet.group);
        List<ComponentRow> rows = new ArrayList<>();
        List<ScoreInput> totals = new ArrayList<>();
        for (ComponentInput input : body.rows) {
            ComponentRow saved = input == null ? null : expected.remove(input.studentId);
            if (saved == null) throw rosterChanged();
            ComponentRow row = input.checked(saved, weights);
            if ("DEFERRED".equals(saved.examState()) && !"DEFERRED".equals(row.examState())
                    && jdbc.queryForObject("""
                      SELECT COUNT(*) FROM academic_request WHERE kind='DEFER' AND status='APPROVED'
                      AND course_id=? AND actor_id=?
                      """,Integer.class,sheet.course,input.studentId)>0)
                throw ResultStore.conflict("已批准缓考，不能直接修改考试状态");
            rows.add(row);
            totals.add(new ScoreInput(row.studentId(), row.total(weights)));
        }
        if (!expected.isEmpty()) throw rosterChanged();

        return sheets.saveComponentTotals(teacher, sheet.course, sheet.group, new SaveScoresRequest(body.version, totals),
                () -> saveComponents(sheet, teacher, weights, rows));
    }

    private void saveComponents(Sheet sheet, String teacher, Weights weights, List<ComponentRow> rows) {
        jdbc.update("DELETE FROM result_scheme WHERE scoresheet_id=?", sheet.id);
        jdbc.update("""
                INSERT INTO result_scheme(scoresheet_id,practice_pct,routine_pct,exam_pct,revision,saved_by,saved_at)
                VALUES(?,?,?,?,?,?,?)
                """, sheet.id, weights.practice(), weights.routine(), weights.exam(), sheet.version + 1, teacher, Times.now());
        jdbc.batchUpdate("""
                INSERT INTO result_component(scoresheet_id,student_id,exam_state,practice_score,routine_score,exam_score)
                VALUES(?,?,?,?,?,?)
                ON DUPLICATE KEY UPDATE exam_state=?,practice_score=?,routine_score=?,exam_score=?
                """, rows.stream().map(row -> new Object[]{sheet.id, row.studentId(), row.examState(),
                row.practice(), row.routine(), row.exam(), row.examState(), row.practice(), row.routine(), row.exam()}).toList());
    }

    private RuntimeException rosterChanged() {
        return ResultStore.conflict("成员名单有变化或重复，请重新加载本班名单");
    }
}
