package com.example.sms.directory;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.AuthInterceptor;
import jakarta.servlet.http.HttpServletRequest;
import com.example.sms.common.ApiException;
import com.example.sms.directory.dto.CreateStudentRequest;
import com.example.sms.directory.dto.ImportStudentsRequest;
import com.example.sms.directory.dto.TransferStudentRequest;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PatchMapping;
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

    private final DirectoryOperationsService directoryOperations;

    public StudentController(StudentAccountService studentAccountService, DirectoryOperationsService directoryOperations) {
        this.studentAccountService = studentAccountService;
        this.directoryOperations = directoryOperations;
    }

    @PostMapping("/student-accounts/import")
    public ResponseEntity<Map<String, Object>> importStudents(@RequestBody(required = false) ImportStudentsRequest request,
                                                               HttpServletRequest http) {
        AuthContext.requireDirectoryStaff();
        Map<String, Object> body = directoryOperations.importStudents(request, AuthInterceptor.extractToken(http));
        return ResponseEntity.status(Boolean.TRUE.equals(body.get("dryRun")) ? HttpStatus.OK : HttpStatus.CREATED)
                .body(body);
    }

    @PatchMapping("/students/{studentId}/class")
    public Map<String, Object> transferStudent(@PathVariable String studentId,
                                             @RequestBody(required = false) TransferStudentRequest request) {
        AuthContext.requireDirectoryStaff();
        return directoryOperations.transferStudent(studentId, request);
    }

    /** Keep malformed JSON in the same issue format as semantic import errors. */
    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<Map<String, Object>> invalidBody() {
        // An exception thrown by an @ExceptionHandler is not processed again by the global advice.
        try {
            AuthContext.requireDirectoryStaff();
        } catch (ApiException ex) {
            return ResponseEntity.status(ex.getStatus()).body(Map.of("code", ex.getStatus().value(),
                    "error", ex.getError(), "message", ex.getMessage()));
        }
        return ResponseEntity.badRequest().body(Map.of("code", 400, "error", "INVALID_REQUEST",
                "message", "请求内容无法解析", "issues",
                List.of(DirectoryOperationsService.issue(0, "request", "请求内容无法解析"))));
    }

    /** E4-6：添加学生并建账号（原子操作）。dryRun=true 时只预览，返回 200；真正创建返回 201。 */
    @PostMapping("/student-accounts")
    public ResponseEntity<Map<String, Object>> create(@RequestBody CreateStudentRequest request) {
        AuthContext.requireDirectoryStaff();
        Map<String, Object> body = studentAccountService.create(request);
        boolean dryRun = Boolean.TRUE.equals(request.dryRun());
        return ResponseEntity.status(dryRun ? HttpStatus.OK : HttpStatus.CREATED).body(body);
    }

    /** E4-7：删除学生（无课程成员且无成绩关联）。 */
    @DeleteMapping("/students/{studentId}")
    public Map<String, Object> delete(@PathVariable String studentId) {
        AuthContext.requireDirectoryStaff();
        studentAccountService.delete(studentId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("deleted", true);
        body.put("studentId", studentId);
        return body;
    }
}
