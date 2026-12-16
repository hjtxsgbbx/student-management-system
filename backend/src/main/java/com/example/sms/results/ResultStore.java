package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.results.ResultPublication.ComponentRow;
import com.example.sms.results.ResultPublication.Weights;
import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
class ResultStore {
    static final String HISTORY = "legacy";
    private final JdbcTemplate jdbc;

    ResultStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    record Grade(String sheetId, String studentId, String sno, String studentName, String className,
                 String courseId, String courseName, String subjectCode, String termId, String termTitle,
                 BigDecimal credits, BigDecimal score, int version, String groupId, String status,
                 Weights weights, ComponentRow parts, Integer schemeVersion, String sectionCode) {}

    record Scope(String clause, Object[] params) {}

    // All queries use the current instructor and the enrolled student's id, never client-supplied roles.
    Scope scope(CurrentUser actor) {
        return switch (actor.role().name()) {
            case "ADMIN" -> new Scope("1=1", new Object[0]);
            case "TEACHER" -> new Scope("c.owner_teacher_id=?", new Object[]{actor.userId()});
            case "STUDENT" -> new Scope("m.student_id=?", new Object[]{actor.userId()});
            default -> throw AuthContext.forbidden();
        };
    }

    static final String MEMBERS = """
             FROM scoresheet sh
             JOIN course c ON c.course_id=sh.course_id
             JOIN course_member m ON m.group_id=sh.group_id AND m.course_id=c.course_id
             JOIN student s ON s.student_id=m.student_id
             """;

    List<Grade> grades(CurrentUser actor, boolean includeDrafts) {
        if (includeDrafts && !actor.isTeacher()) throw AuthContext.forbidden();
        return grades(scope(actor), includeDrafts);
    }

    List<Grade> published(String studentId) {
        return grades(new Scope("m.student_id=?", new Object[]{studentId}), false);
    }

    private List<Grade> grades(Scope scope, boolean includeDrafts) {
        String sql = """
                SELECT sh.scoresheet_id,m.student_id,s.sno,s.name,m.joined_class_name,c.course_id,c.name,
                       COALESCE(o.subject_code,c.code),o.term_id,t.title,o.credits,g.score,sh.version,
                       sh.group_id,sh.status,w.practice_pct,w.routine_pct,w.exam_pct,r.exam_state,
                       r.practice_score,r.routine_score,r.exam_score,w.revision,c.code
                """ + MEMBERS + """
                LEFT JOIN score g ON g.scoresheet_id=sh.scoresheet_id AND g.student_id=m.student_id
                LEFT JOIN campus_offering o ON o.course_id=c.course_id
                LEFT JOIN campus_term t ON t.term_id=o.term_id
                LEFT JOIN result_scheme w ON w.scoresheet_id=sh.scoresheet_id
                LEFT JOIN result_component r ON r.scoresheet_id=sh.scoresheet_id AND r.student_id=m.student_id
                WHERE """ + " " + scope.clause + (includeDrafts ? "" : " AND sh.status='CONFIRMED'") +
                " ORDER BY sh.status DESC,t.starts_on DESC,c.code,sh.group_id,s.sno";
        return jdbc.query(sql, (rs, i) -> new Grade(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getString(4), rs.getString(5), rs.getString(6), rs.getString(7), rs.getString(8),
                rs.getString(9) == null ? HISTORY : rs.getString(9),
                rs.getString(10) == null ? "历史课程" : rs.getString(10), rs.getBigDecimal(11),
                rs.getBigDecimal(12), rs.getInt(13), rs.getString(14), rs.getString(15),
                rs.getObject(16) == null ? null : new Weights(rs.getInt(16), rs.getInt(17), rs.getInt(18)),
                rs.getString(19) == null ? null : new ComponentRow(rs.getString(2), rs.getString(19),
                rs.getBigDecimal(20), rs.getBigDecimal(21), rs.getBigDecimal(22)),
                rs.getObject(23, Integer.class), rs.getString(24)), scope.params);
    }

    void lock() {
        jdbc.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE", Integer.class);
    }

    /** Keep the same course-before-sheet ordering as regular score writers. */
    void lockCourse(String sheetId) {
        var course = jdbc.queryForList("""
                SELECT course_id FROM course
                WHERE course_id=(SELECT course_id FROM scoresheet WHERE scoresheet_id=?) FOR UPDATE
                """, String.class, sheetId);
        if (course.isEmpty()) throw missing();
    }

    record Target(String sheetId, String studentId, String owner, int version, BigDecimal score,
                  String examState, String termId) {}

    Target target(CurrentUser actor, String sheetId, String studentId) {
        lockCourse(sheetId);
        List<Target> rows = jdbc.query("""
                SELECT sh.scoresheet_id,m.student_id,c.owner_teacher_id,sh.version,g.score,r.exam_state,o.term_id
                """ + MEMBERS + """
                LEFT JOIN score g ON g.scoresheet_id=sh.scoresheet_id AND g.student_id=m.student_id
                LEFT JOIN result_component r ON r.scoresheet_id=sh.scoresheet_id AND r.student_id=m.student_id
                LEFT JOIN campus_offering o ON o.course_id=c.course_id
                WHERE sh.scoresheet_id=? AND m.student_id=? AND sh.status='CONFIRMED' FOR UPDATE
                """, (rs, i) -> new Target(rs.getString(1), rs.getString(2), rs.getString(3), rs.getInt(4),
                rs.getBigDecimal(5), rs.getString(6), rs.getString(7) == null ? HISTORY : rs.getString(7)),
                sheetId, studentId);
        if (rows.isEmpty()) throw missing();
        Target target = rows.get(0);
        if (actor.isTeacher() && !actor.userId().equals(target.owner)
                || actor.isStudent() && !actor.userId().equals(target.studentId)) throw AuthContext.forbidden();
        return target;
    }

    static String id() {
        return UUID.randomUUID().toString().replace("-", "");
    }

    static String note(String text) {
        String value = text == null ? "" : text.strip();
        if (value.isBlank() || value.length() > 500) {
            throw ValidationEx.field("note", null, "请填写 1 至 500 字的说明");
        }
        return value;
    }

    static void checkScore(BigDecimal n) {
        if (n != null && (n.signum() < 0 || n.compareTo(BigDecimal.valueOf(100)) > 0
                || n.stripTrailingZeros().scale() > 1)) {
            throw ValidationEx.field("score", null, "分数应在 0 至 100 之间，最多一位小数");
        }
    }

    static ApiException conflict(String message) {
        return ApiException.of(HttpStatus.CONFLICT, "RESULT_CONFLICT", message);
    }

    static ApiException missing() {
        return ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "未找到对应的已公布记录");
    }
}
