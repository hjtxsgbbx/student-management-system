package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import com.example.sms.schedule.OfferingSnapshot;
import com.example.sms.common.Times;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/results/curriculum")
public class CurriculumController {
    private final JdbcTemplate jdbc;
    private final ResultStore store;

    public CurriculumController(JdbcTemplate jdbc, ResultStore store) {
        this.jdbc = jdbc;
        this.store = store;
    }

    private String admin() {
        var actor = AuthContext.require();
        if (!"ADMIN".equals(actor.role().name())) throw AuthContext.forbidden();
        return actor.userId();
    }

    record Cohort(String id, String name, String major, Integer year, String faculty) {}
    record Subject(String courseId, String code, String name, BigDecimal credits, String term, int revision) {}
    record Required(String classId, String code, String name, BigDecimal credits) {}
    record Curriculum(List<Cohort> classes, List<Subject> subjects, List<Required> required) {}
    record Assignment(String classId, String courseId, Integer expectedRevision, String expectedCode) {}
    record Removal(String classId, String code) {}

    @GetMapping
    public Curriculum list() {
        admin();
        List<Cohort> classes = jdbc.query("""
                SELECT c.class_id,c.name,p.major,p.entry_year,p.faculty FROM school_class c
                LEFT JOIN campus_program p ON p.class_id=c.class_id ORDER BY c.name
                """, (rs, i) -> new Cohort(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getObject(4, Integer.class), rs.getString(5)));
        List<Subject> subjects = jdbc.query("""
                SELECT c.course_id,o.subject_code,c.name,o.credits,t.title,o.revision FROM campus_offering o
                JOIN course c ON o.course_id=c.course_id JOIN campus_term t ON t.term_id=o.term_id
                ORDER BY t.starts_on DESC,o.subject_code
                """, (rs, i) -> new Subject(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getBigDecimal(4), rs.getString(5), rs.getInt(6)));
        List<Required> required = jdbc.query("""
                SELECT class_id,subject_code,course_name,credits FROM result_required ORDER BY class_id,subject_code
                """, (rs, i) -> new Required(rs.getString(1), rs.getString(2), rs.getString(3), rs.getBigDecimal(4)));
        return new Curriculum(classes, subjects, required);
    }

    @PostMapping
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Boolean> assign(@RequestBody Assignment request) {
        String actor = admin();
        store.lock();
        new OfferingSnapshot(request.expectedRevision,request.expectedCode,null).verify(jdbc,request.courseId,false);
        if (jdbc.queryForList("SELECT class_id FROM school_class WHERE class_id=? FOR UPDATE", request.classId).isEmpty()) {
            throw ResultStore.conflict("班级已变化，请刷新");
        }
        try {
            int count = jdbc.update("""
                    INSERT INTO result_required(class_id,subject_code,course_name,credits,created_by,created_at)
                    SELECT cl.class_id,UPPER(o.subject_code),c.name,o.credits,?,?
                    FROM school_class cl CROSS JOIN campus_offering o JOIN course c ON o.course_id=c.course_id
                    WHERE cl.class_id=? AND c.course_id=?
                    """, actor, Times.now(), request.classId, request.courseId);
            if (count != 1) throw ResultStore.conflict("班级或开课记录已变化");
        } catch (DuplicateKeyException ex) {
            throw ResultStore.conflict("该班已设置同一课程代码的必修要求");
        }
        return Map.of("assigned", true);
    }

    @PostMapping("/remove")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Boolean> remove(@RequestBody Removal request) {
        admin();
        store.lock();
        if (jdbc.update("DELETE FROM result_required WHERE class_id=? AND subject_code=?",
                request.classId, request.code) != 1) throw ResultStore.conflict("该要求已移除");
        return Map.of("removed", true);
    }
}
