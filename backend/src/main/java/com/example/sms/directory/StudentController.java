package com.example.sms.directory;

import com.example.sms.auth.AuthContext;
import com.example.sms.directory.dto.CreateStudentRequest;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** P4 学生账号部分：E4-6 添加学生、E4-7 删除学生。 */
@RestController
@RequestMapping("/api")
public class StudentController {

    private final StudentAccountService studentAccountService;

    public StudentController(StudentAccountService studentAccountService) {
        this.studentAccountService = studentAccountService;
    }

    /** E4-6：添加学生并建账号（原子操作）。dryRun=true 时只预览，返回 200；真正创建返回 201。 */
    @PostMapping("/student-accounts")
    public ResponseEntity<Map<String, Object>> create(@RequestBody CreateStudentRequest request) {
        AuthContext.requireTeacher();
        Map<String, Object> body = studentAccountService.create(request);
        boolean dryRun = Boolean.TRUE.equals(request.dryRun());
        return ResponseEntity.status(dryRun ? HttpStatus.OK : HttpStatus.CREATED).body(body);
    }

    /** E4-7：删除学生（无课程成员且无成绩关联）。 */
    @DeleteMapping("/students/{studentId}")
    public Map<String, Object> delete(@PathVariable String studentId) {
        AuthContext.requireTeacher();
        studentAccountService.delete(studentId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("deleted", true);
        body.put("studentId", studentId);
        return body;
    }
}
