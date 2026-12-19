package com.example.sms.directory;

import com.example.sms.common.ApiException;
import com.example.sms.common.IdGenerator;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.directory.dto.ClassItem;
import com.example.sms.domain.SchoolClass;
import com.example.sms.domain.Student;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.StudentMapper;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * P4 左栏：班级（共享目录，全体教师共同维护，BR01）。
 *
 * <p>BR06：人数为 0 也可能不能删——只要被历史课程分组引用就必须拒绝。
 */
@Service
public class ClassService {

    private static final int DEFAULT_PAGE_SIZE = 5;
    private static final int MAX_PAGE_SIZE = 100;   // 防止 pageSize=1000000 这类请求

    private final SchoolClassMapper classMapper;
    private final StudentMapper studentMapper;
    private final IdGenerator idGenerator;
    private final org.springframework.jdbc.core.JdbcTemplate db;

    public ClassService(SchoolClassMapper classMapper, StudentMapper studentMapper,
                        IdGenerator idGenerator, org.springframework.jdbc.core.JdbcTemplate db) {
        this.db=db;
        this.classMapper = classMapper;
        this.studentMapper = studentMapper;
        this.idGenerator = idGenerator;
    }

    @Transactional(readOnly = true)
    public List<ClassItem> list() {
        return classMapper.findAll().stream()
                .map(row -> new ClassItem(row.getClassId(), row.getName(),
                        row.getStudentCount() == null ? 0 : row.getStudentCount()))
                .toList();
    }

    @Transactional
    public SchoolClass create(String rawName) {
        String name = trim(rawName);
        if (name.isEmpty()) {
            throw ValidationEx.field("name", rawName, "班级名称不能为空");
        }
        if (classMapper.findByName(name) != null) {
            throw ApiException.of(HttpStatus.CONFLICT, "NAME_TAKEN", "该班级名称已存在");
        }

        SchoolClass row = new SchoolClass();
        row.setName(name);
        row.setCreatedAt(Times.now());

        // 同 CourseService：ID 撞号就换号重试；名称被并发占用则给 409
        for (int attempt = 1; ; attempt++) {
            row.setClassId(idGenerator.next("class", "cls_", 2));
            try {
                classMapper.insert(row);
                return row;
            } catch (DuplicateKeyException e) {
                if (classMapper.findByName(name) != null) {
                    throw ApiException.of(HttpStatus.CONFLICT, "NAME_TAKEN", "该班级名称已存在");
                }
                if (attempt >= 5) {
                    throw e;
                }
            }
        }
    }

    /** 改名不改 classId：学生归属与课程分组都不动（P4 规则 7）。 */
    @Transactional
    public SchoolClass rename(String classId, String rawName) {
        SchoolClass existing = requireClass(classId);
        String name = trim(rawName);
        if (name.isEmpty()) {
            throw ValidationEx.field("name", rawName, "班级名称不能为空");
        }
        SchoolClass sameName = classMapper.findByName(name);
        if (sameName != null && !sameName.getClassId().equals(classId)) {
            throw ApiException.of(HttpStatus.CONFLICT, "NAME_TAKEN", "该班级名称已存在");
        }

        classMapper.updateName(classId, name);
        existing.setName(name);
        return existing;
    }

    /** 删除班级：仍有学生，或人数为 0 但被历史课程分组引用 → 拒绝（BR06）。 */
    @Transactional
    public void delete(String classId) {
        // Match import/transfer lock ordering. In MySQL REPEATABLE READ an unlocked empty-count
        // snapshot followed by DELETE ... NOT EXISTS can deadlock an incoming student UPDATE.
        // Acquire the class gate before the first consistent read, then count its references.
        if (studentMapper.findClassByIdForUpdate(classId) == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级已被删除");
        }

        int studentCount = classMapper.countStudents(classId);
        int groupRefs = classMapper.countGroupRefs(classId);
        if (studentCount > 0 || groupRefs > 0) {
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("studentCount", studentCount);
            relation.put("historyCourseGroupRefs", groupRefs);
            relation.put("hasScoreSheet", classMapper.countScoreSheets(classId) > 0);

            String message = studentCount > 0
                    ? "班级仍被引用，无法删除"
                    : "班级人数为 0，但仍被历史课程分组引用，无法删除";
            throw ApiException.withDetails(HttpStatus.CONFLICT, "CLASS_IN_USE", message,
                    Map.of("relation", relation));
        }
        int required = db.queryForObject("SELECT COUNT(*) FROM result_required WHERE class_id=?", Integer.class, classId);
        var majors = db.queryForList("SELECT major FROM campus_program WHERE class_id=?", String.class, classId);
        if (required > 0 || !majors.isEmpty()) {
            throw ApiException.withDetails(HttpStatus.CONFLICT, "CLASS_CONFIGURED",
                    "请教务先解除专业归属和必修要求，配置仍保留。",
                    Map.of("major", majors.isEmpty() ? "" : majors.get(0), "required", required));
        }
        if (db.queryForObject("SELECT COUNT(*) FROM academic_policy WHERE cohort=? AND credit_limit IS NOT NULL",
                Integer.class,classId)>0) throw ApiException.of(HttpStatus.CONFLICT,"CLASS_POLICY","请先在教务申请中取消该班的学分上限");
        db.update("DELETE FROM academic_policy WHERE cohort=?",classId);
        // 条件删除兜底：预检与删除之间仍可能有人加学生 / 建分组
        int deleted = classMapper.deleteIfUnused(classId);
        if (deleted == 0) {
            SchoolClass still = classMapper.findById(classId);
            if (still == null) {
                throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级已被删除");
            }
            int students = classMapper.countStudents(classId);
            int refs = classMapper.countGroupRefs(classId);
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("studentCount", students);
            relation.put("historyCourseGroupRefs", refs);
            relation.put("hasScoreSheet", classMapper.countScoreSheets(classId) > 0);
            String message = students > 0
                    ? "班级仍被引用，无法删除"
                    : "班级人数为 0，但仍被历史课程分组引用，无法删除";
            throw ApiException.withDetails(HttpStatus.CONFLICT, "CLASS_IN_USE", message,
                    Map.of("relation", relation));
        }
    }

    /**
     * 右栏：该班学生（学号前缀 或 姓名片段搜索 + 分页）。
     *
     * <p>返回体按「是否有搜索词」变化：搜索态才带 query 与 matchedOf，
     * 页面据此区分「该班为空」与「搜索无匹配」。
     */
    @Transactional(readOnly = true)
    public Map<String, Object> listStudents(String classId, String q, Integer page, Integer pageSize) {
        SchoolClass clazz = requireClass(classId);

        String query = q == null || q.isBlank() ? null : q.trim();
        int size = pageSize == null || pageSize < 1
                ? DEFAULT_PAGE_SIZE : Math.min(pageSize, MAX_PAGE_SIZE);
        int total = studentMapper.countInClass(classId, query);
        // 页码夹到 [1, 总页数]，避免翻过头看到空列表却显示「第 9 / 2 页」
        int maxPage = Math.max(1, (total + size - 1) / size);
        int currentPage = page == null || page < 1 ? 1 : Math.min(page, maxPage);
        int offset = (currentPage - 1) * size;

        List<Student> rows = studentMapper.searchInClass(classId, query, size, offset);

        List<Map<String, Object>> items = new ArrayList<>();
        for (Student row : rows) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("studentId", row.getStudentId());
            item.put("sno", row.getSno());
            item.put("name", row.getName());
            item.put("classId", row.getClassId());
            item.put("className", row.getClassName());
            // 是否已领账号：NULL 表示教师建了档案、学生还没自助注册
            item.put("registered", row.getLoginName() != null);
            items.add(item);
        }

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("classId", clazz.getClassId());
        body.put("className", clazz.getName());
        if (query != null) {
            body.put("query", query);
        }
        body.put("total", total);
        if (query != null) {
            // 搜索无匹配时页面要能显示「6 人中 0 人命中」
            body.put("matchedOf", studentMapper.countInClass(classId, null));
        }
        body.put("page", currentPage);
        body.put("pageSize", size);
        body.put("items", items);
        return body;
    }

    @Transactional(readOnly = true)
    public SchoolClass requireClass(String classId) {
        SchoolClass clazz = classMapper.findById(classId);
        if (clazz == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级已被删除");
        }
        return clazz;
    }

    private static String trim(String value) {
        return value == null ? "" : value.trim();
    }
}
