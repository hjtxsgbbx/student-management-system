package com.example.sms.results;

import com.example.sms.common.Times;
import com.example.sms.results.ResultStore.Grade;
import com.fasterxml.jackson.annotation.JsonGetter;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class TranscriptService {
    private final JdbcTemplate jdbc;
    private final ResultStore store;
    private final ObjectMapper json;

    TranscriptService(JdbcTemplate jdbc, ResultStore store, ObjectMapper json) {
        this.jdbc = jdbc;
        this.store = store;
        this.json = json;
    }

    record Student(String sno, String name, String className, String major, Integer entryYear) {}
    record Line(String subjectCode, String courseName, BigDecimal credits, BigDecimal score, BigDecimal points,
                String state, int attempts, String className) {}
    record Term(String termId, String title, Student student, List<Line> courses) {}
    record Version(String termId, int revision, OffsetDateTime createdAt) {}
    record Requirement(String code, String courseName, BigDecimal credits, String termTitle, BigDecimal score,
                       BigDecimal points, String status) {
        @JsonGetter("earned")
        public BigDecimal earned() {
            return "PASSED".equals(status) ? credits : BigDecimal.ZERO;
        }
    }
    record Progress(BigDecimal earned, BigDecimal planned, BigDecimal gpa, List<Requirement> subjects,
                    List<String> requiredCodes) {}
    record Portfolio(Student student, List<Term> terms, List<Version> versions, Progress progress) {}
    record Attempt(String sheetId, String kind) {}

    private Student profile(String studentId) {
        return jdbc.query("""
                SELECT s.sno,s.name,c.name,p.major,p.entry_year FROM student s
                LEFT JOIN school_class c ON c.class_id=s.class_id LEFT JOIN campus_program p ON p.class_id=s.class_id
                WHERE s.student_id=?
                """, (rs, i) -> new Student(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                rs.getObject(5, Integer.class)), studentId).stream().findFirst().orElseThrow(ResultStore::missing);
    }

    private static BigDecimal points(BigDecimal score) {
        if (score == null) return null;
        if (score.compareTo(BigDecimal.valueOf(60)) < 0) return BigDecimal.ZERO;
        return score.movePointLeft(1).subtract(BigDecimal.valueOf(5)).min(BigDecimal.valueOf(4));
    }

    private List<Term> terms(String studentId, Student student, List<Grade> grades) {
        Map<String, List<String>> attempts = new LinkedHashMap<>();
        jdbc.query("""
                SELECT scoresheet_id,kind FROM result_change
                WHERE student_id=? AND status='APPROVED' AND kind IN ('MAKEUP','RETAKE','DEFERRED_EXAM')
                ORDER BY applied_version
                """, (rs, i) -> new Attempt(rs.getString(1), rs.getString(2)), studentId)
                .forEach(a -> attempts.computeIfAbsent(a.sheetId, k -> new ArrayList<>()).add(a.kind));
        Map<String, Term> terms = new LinkedHashMap<>();
        for (Grade g : grades) {
            boolean missed = g.parts() != null && g.parts().exempt();
            if (g.score() == null && !missed) continue;
            List<String> extra = attempts.getOrDefault(g.sheetId(), List.of());
            String state = extra.isEmpty() ? (missed ? g.parts().examState() : "REGULAR") : extra.get(extra.size() - 1);
            Term term = terms.computeIfAbsent(g.termId(), k -> new Term(k, g.termTitle(), student, new ArrayList<>()));
            term.courses.add(new Line(g.subjectCode(), g.courseName(), g.credits(), g.score(), points(g.score()),
                    state, 1 + (int)extra.stream().filter(k->!"DEFERRED_EXAM".equals(k)).count(), g.className()));
        }
        return List.copyOf(terms.values());
    }

    Portfolio portfolio(String studentId) {
        Student student = profile(studentId);
        List<Grade> grades = store.published(studentId);
        List<Version> versions = jdbc.query("""
                SELECT term_id,revision,created_at FROM result_transcript WHERE student_id=?
                ORDER BY created_at DESC,revision DESC
                """, (rs, i) -> new Version(rs.getString(1), rs.getInt(2),
                Times.of(rs.getObject(3, LocalDateTime.class))), studentId);
        return new Portfolio(student, terms(studentId, student, grades), versions, progress(studentId, grades));
    }

    // Preserve the latest pass first. With no pass, use the latest published result,
    // including an explicit exam state. A draft or a missing score has no effect.
    private static Map<String, Requirement> effective(List<Grade> grades, String proposedSheet, BigDecimal proposal) {
        Map<String, Requirement> best = new LinkedHashMap<>();
        for (Grade grade : grades) {
            if (grade.credits() == null) continue;
            BigDecimal score = grade.sheetId().equals(proposedSheet) ? proposal : grade.score();
            String status;
            if (score != null) {
                status = score.compareTo(BigDecimal.valueOf(60)) >= 0 ? "PASSED" : "FAILED";
            } else if (grade.parts() != null && grade.parts().exempt()) {
                status = grade.parts().examState();
            } else continue;
            String key = grade.subjectCode().toUpperCase(Locale.ROOT);
            var item = new Requirement(grade.subjectCode(), grade.courseName(), grade.credits(),
                    grade.termTitle(), score, points(score), status);
            best.merge(key, item, (old, next) ->
                    !"PASSED".equals(old.status) && "PASSED".equals(next.status) ? next : old);
        }
        return best;
    }

    record CreditEffect(String status, String termTitle, BigDecimal score, BigDecimal earned, BigDecimal points) {
        // A browser round trip can turn 3.0 into 3. Compare amounts independent of scale.
        CreditEffect {
            if (score != null) score = score.stripTrailingZeros();
            if (earned != null) earned = earned.stripTrailingZeros();
            if (points != null) points = points.stripTrailingZeros();
        }

        static CreditEffect of(Requirement r) {
            if (r == null) return new CreditEffect("PENDING", null, null, BigDecimal.ZERO, null);
            return new CreditEffect(r.status, r.termTitle, r.score, r.earned(), r.points);
        }
    }

    record Impact(String changeId, int version, CreditEffect before, CreditEffect after) {}

    /** Limit the preview to the affected subject. No transcript is created or returned. */
    Impact impact(String id, String studentId, String sheetId, BigDecimal original, BigDecimal proposal) {
        List<Grade> grades = store.published(studentId);
        Grade target = grades.stream().filter(g -> g.sheetId().equals(sheetId))
                .findFirst().orElseThrow(ResultStore::missing);
        if (!Objects.equals(original, target.score())) throw ResultStore.conflict("原分已变化，请驳回后重新申请");
        if (target.credits() == null) {
            var history = new CreditEffect("HISTORY", null, null, null, null);
            return new Impact(id, target.version(), history, history);
        }
        String code = target.subjectCode().toUpperCase(Locale.ROOT);
        return new Impact(id, target.version(), CreditEffect.of(effective(grades, null, null).get(code)),
                CreditEffect.of(effective(grades, sheetId, proposal).get(code)));
    }

    private Progress progress(String studentId, List<Grade> grades) {
        Map<String, Requirement> best = effective(grades, null, null);
        List<Requirement> enrolled = jdbc.query("""
                SELECT o.subject_code,c.name,o.credits,t.title
                FROM course_member m JOIN course c ON c.course_id=m.course_id
                JOIN campus_offering o ON o.course_id=c.course_id JOIN campus_term t ON t.term_id=o.term_id
                WHERE m.student_id=? ORDER BY t.starts_on DESC,o.subject_code
                """, (rs, i) -> new Requirement(rs.getString(1), rs.getString(2), rs.getBigDecimal(3),
                rs.getString(4), null, null, "PENDING"), studentId);
        Map<String, Requirement> subjects = new LinkedHashMap<>();
        for (Requirement r : enrolled) {
            String key = r.code.toUpperCase(Locale.ROOT);
            subjects.putIfAbsent(key, best.getOrDefault(key, r));
        }
        List<Requirement> required = jdbc.query("""
                SELECT r.subject_code,r.course_name,r.credits FROM student s
                JOIN result_required r ON r.class_id=s.class_id WHERE s.student_id=? ORDER BY r.subject_code
                """, (rs, i) -> new Requirement(rs.getString(1), rs.getString(2), rs.getBigDecimal(3),
                null, null, null, "NOT_ENROLLED"), studentId);
        for (Requirement r : required) subjects.putIfAbsent(r.code.toUpperCase(Locale.ROOT), r);
        BigDecimal earned = BigDecimal.ZERO;
        BigDecimal planned = BigDecimal.ZERO;
        BigDecimal weighted = BigDecimal.ZERO;
        for (Requirement item : subjects.values()) {
            planned = planned.add(item.credits);
            BigDecimal received = item.earned();
            earned = earned.add(received);
            if (received.signum() > 0) weighted = weighted.add(received.multiply(item.points));
        }
        return new Progress(earned, planned, earned.signum() == 0 ? null : weighted.divide(earned, 2, RoundingMode.HALF_UP),
                List.copyOf(subjects.values()), required.stream().map(r -> r.code.toUpperCase(Locale.ROOT)).toList());
    }

    record Saved(int revision, String content) {}

    /** Caller holds the campus mutex. Identical content reuses the existing immutable revision. */
    int archive(String studentId, String termId) {
        Term term = terms(studentId, profile(studentId), store.published(studentId)).stream()
                .filter(t -> t.termId.equals(termId)).findFirst().orElse(null);
        if (term == null) return 0;
        String content;
        try {
            content = json.writeValueAsString(term);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("成绩单留档失败", ex);
        }
        Saved last = jdbc.query("""
                SELECT revision,snapshot_json FROM result_transcript WHERE student_id=? AND term_id=?
                ORDER BY revision DESC LIMIT 1
                """, (rs, i) -> new Saved(rs.getInt(1), rs.getString(2)), studentId, termId)
                .stream().findFirst().orElse(new Saved(0, null));
        if (Objects.equals(last.content, content)) return last.revision;
        jdbc.update("""
                INSERT INTO result_transcript(student_id,term_id,revision,created_at,snapshot_json) VALUES(?,?,?,?,?)
                """, studentId, termId, last.revision + 1, Times.now(), content);
        return last.revision + 1;
    }

    Term read(String studentId, String termId, int revision) {
        String content = jdbc.queryForList("""
                SELECT snapshot_json FROM result_transcript WHERE student_id=? AND term_id=? AND revision=?
                """, String.class, studentId, termId, revision).stream().findFirst().orElseThrow(ResultStore::missing);
        try {
            return json.readValue(content, Term.class);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("成绩单留档无法读取", ex);
        }
    }
}
