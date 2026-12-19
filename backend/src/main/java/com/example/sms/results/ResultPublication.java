package com.example.sms.results;

import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/** The normal scoresheet confirmation path calls this while holding the sheet lock. */
@Component
public class ResultPublication {
    private final JdbcTemplate jdbc;

    public ResultPublication(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public boolean usesComponents(String sheetId) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM result_scheme WHERE scoresheet_id=?",
                Integer.class, sheetId) > 0;
    }

    record Weights(Integer practice, Integer routine, Integer exam) {
        void validate() {
            if (!percent(practice) || !percent(routine) || !percent(exam) || practice + routine + exam != 100) {
                throw ValidationEx.field("weights", null, "每项权重为 0 至 100 的整数，合计须为 100%");
            }
        }

        private boolean percent(Integer n) {
            return n != null && n >= 0 && n <= 100;
        }
    }

    record ComponentRow(String studentId, String examState, BigDecimal practice, BigDecimal routine, BigDecimal exam) {
        boolean exempt() {
            return "ABSENT".equals(examState) || "DEFERRED".equals(examState);
        }

        BigDecimal total(Weights w) {
            if (exempt()) {
                if (exam != null) throw ValidationEx.field("exam", null, "缺考或缓考时请清空期末分");
                return null;
            }
            if (!"REGULAR".equals(examState)) throw ValidationEx.field("examState", null, "请选择考试状态");
            if ((w.practice > 0 && practice == null) || (w.routine > 0 && routine == null)
                    || (w.exam > 0 && exam == null)) return null;
            return portion(practice, w.practice).add(portion(routine, w.routine))
                    .add(portion(exam, w.exam)).movePointLeft(2).setScale(1, RoundingMode.HALF_UP);
        }

        private BigDecimal portion(BigDecimal value, int weight) {
            return weight == 0 ? BigDecimal.ZERO : value.multiply(BigDecimal.valueOf(weight));
        }
    }

    public Set<String> deferred(String sheetId, boolean pending) {
        return new HashSet<>(jdbc.queryForList("""
                SELECT r.actor_id FROM academic_request r
                JOIN course_member m ON m.course_id=r.course_id AND m.student_id=r.actor_id
                JOIN scoresheet sh ON sh.group_id=m.group_id
                WHERE sh.scoresheet_id=? AND r.kind='DEFER' AND
                """ + (pending ? " r.open_key IS NOT NULL" : " r.status='APPROVED'"),String.class,sheetId));
    }

    public Set<String> validate(Scoresheet sheet, List<ScoreRow> all) {
        String id = sheet.getScoresheetId();
        List<Weights> schemes = jdbc.query("""
                SELECT practice_pct,routine_pct,exam_pct FROM result_scheme WHERE scoresheet_id=?
                """, (rs, i) -> new Weights(rs.getInt(1), rs.getInt(2), rs.getInt(3)), id);
        if (!deferred(id,true).isEmpty()) throw ApiException.of(HttpStatus.CONFLICT,"DEFER_PENDING",
                "本班有待审核缓考，办结并核对成绩单后再公布");
        Set<String> approved=deferred(id,false);
        if (all.stream().anyMatch(row->approved.contains(row.getStudentId()) &&
                (row.getScore()!=null || !"DEFERRED".equals(row.getExamState()))))
            throw ApiException.of(HttpStatus.CONFLICT,"DEFER_CHANGED","缓考记录与成绩不一致，无法公布");
        if (schemes.isEmpty()) return approved;
        Weights weights = schemes.get(0);
        weights.validate();
        Map<String, ComponentRow> components = jdbc.query("""
                SELECT student_id,exam_state,practice_score,routine_score,exam_score
                FROM result_component WHERE scoresheet_id=?
                """, (rs, i) -> new ComponentRow(rs.getString(1), rs.getString(2),
                rs.getBigDecimal(3), rs.getBigDecimal(4), rs.getBigDecimal(5)), id)
                .stream().collect(Collectors.toMap(ComponentRow::studentId, Function.identity()));
        Set<String> exempt = new HashSet<>();
        for (ScoreRow student : all) {
            ComponentRow row = components.get(student.getStudentId());
            if (row != null && row.exempt() && student.getScore() == null) {
                exempt.add(student.getStudentId());
                continue;
            }
            BigDecimal calculated = row == null ? null : row.total(weights);
            if (calculated == null || student.getScore() == null || calculated.compareTo(student.getScore()) != 0) {
                throw ApiException.of(HttpStatus.CONFLICT, "INCOMPLETE_COMPONENTS",
                        student.getSno() + " 的必填项缺失或总分不符，请到分项计分重新核对并暂存");
            }
        }
        return exempt;
    }

    public void removed(String scoresheetId, String studentId) {
        jdbc.update("DELETE FROM result_component WHERE scoresheet_id=? AND student_id=?", scoresheetId, studentId);
        jdbc.update("""
                DELETE FROM result_scheme WHERE scoresheet_id=?
                    AND NOT EXISTS (SELECT 1 FROM scoresheet sh JOIN course_member m ON m.group_id=sh.group_id
                                    WHERE sh.scoresheet_id=? AND m.student_id<>?)
                """, scoresheetId, scoresheetId, studentId);
    }
}
