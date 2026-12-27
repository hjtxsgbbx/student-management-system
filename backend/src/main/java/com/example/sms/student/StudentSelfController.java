package com.example.sms.student;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.student.dto.StudentSelfResponse;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** P6 学生侧：E6-1 / E6-2（本页没有任何可写操作）。 */
@RestController
@RequestMapping("/api/student")
public class StudentSelfController {

    private final StudentSelfService studentSelfService;

    public StudentSelfController(StudentSelfService studentSelfService) {
        this.studentSelfService = studentSelfService;
    }

    /** E6-1：本人身份与当前班级。 */
    @GetMapping("/me")
    public StudentSelfResponse me() {
        CurrentUser user = AuthContext.requireStudent();
        return studentSelfService.me(user.userId());
    }

    /** E6-2：本人已加入的全部课程与成绩（?status=PASSED|FAILED|UNPUBLISHED）。 */
    @GetMapping("/courses")
    public Map<String, Object> courses(@RequestParam(required = false) String status,
                                       @RequestParam(defaultValue = "false") boolean includeProfile) {
        CurrentUser user = AuthContext.requireStudent();
        return studentSelfService.courses(user.userId(), status, includeProfile);
    }
}
