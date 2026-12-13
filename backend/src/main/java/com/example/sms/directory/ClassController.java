package com.example.sms.directory;

import com.example.sms.auth.AuthContext;
import com.example.sms.directory.dto.ClassItem;
import com.example.sms.directory.dto.ClassRequest;
import com.example.sms.domain.SchoolClass;
import com.example.sms.common.Times;
import jakarta.validation.Valid;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** P4 班级与学生目录 · 班级部分：E4-1 ~ E4-5。 */
@RestController
@RequestMapping("/api/classes")
public class ClassController {

    private final ClassService classService;

    public ClassController(ClassService classService) {
        this.classService = classService;
    }

    /** E4-1：共享班级列表（全体教师共同维护，不是「我的班级」）。 */
    @GetMapping
    public Map<String, Object> list() {
        AuthContext.requireDirectoryStaff();
        List<ClassItem> items = classService.list();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("items", items);
        return body;
    }

    /** E4-2：新建班级（名称全局唯一）。 */
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Map<String, Object> create(@Valid @RequestBody ClassRequest request) {
        AuthContext.requireDirectoryStaff();
        SchoolClass created = classService.create(request.name());
        return toBody(created, 0);
    }

    /** E4-3：重命名（只改名称，不改 classId）。 */
    @PatchMapping("/{classId}")
    public Map<String, Object> rename(@PathVariable String classId,
                                      @Valid @RequestBody ClassRequest request) {
        AuthContext.requireDirectoryStaff();
        SchoolClass updated = classService.rename(classId, request.name());
        int studentCount = updated.getStudentCount() == null ? 0 : updated.getStudentCount();
        return toBody(updated, studentCount);
    }

    /** E4-4：删除班级（无学生且未被历史课程分组引用）。 */
    @DeleteMapping("/{classId}")
    public Map<String, Object> delete(@PathVariable String classId) {
        AuthContext.requireDirectoryStaff();
        classService.delete(classId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("deleted", true);
        body.put("classId", classId);
        return body;
    }

    /** E4-5：该班学生（支持学号前缀／姓名片段搜索与分页）。 */
    @GetMapping("/{classId}/students")
    public Map<String, Object> students(@PathVariable String classId,
                                        @RequestParam(required = false) String q,
                                        @RequestParam(required = false) Integer page,
                                        @RequestParam(required = false) Integer pageSize) {
        AuthContext.requireDirectoryStaff();
        return classService.listStudents(classId, q, page, pageSize);
    }

    private Map<String, Object> toBody(SchoolClass row, int studentCount) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("classId", row.getClassId());
        body.put("name", row.getName());
        body.put("studentCount", studentCount);
        body.put("createdAt", Times.of(row.getCreatedAt()));
        return body;
    }
}
