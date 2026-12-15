package com.example.sms.course;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.course.dto.CourseItem;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.course.dto.EditCourseRequest;
import jakarta.validation.Valid;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** P3 我的课程：E3-1 / E3-2 / E3-3。 */
@RestController
@RequestMapping("/api/teacher/courses")
public class CourseController {

    private final CourseService courseService;

    public CourseController(CourseService courseService) {
        this.courseService = courseService;
    }

    /** E3-1：本人创建的课程列表（含三项统计）。 */
    @GetMapping
    public Map<String, Object> list(@RequestParam(required = false) String q) {
        CurrentUser user = AuthContext.requireTeacher();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("items", courseService.list(user.userId(), q));
        return body;
    }

    /** E3-2：新建课程，归属自动记为当前登录教师。 */
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public CourseItem create(@Valid @RequestBody CreateCourseRequest request) {
        CurrentUser user = AuthContext.requireTeacher();
        return courseService.create(user.userId(), request);
    }

    @PutMapping("/{courseId}")
    public CourseItem edit(@PathVariable String courseId, @Valid @RequestBody EditCourseRequest request) {
        return courseService.edit(AuthContext.requireTeacher(), courseId, request);
    }

    /** E3-3：删除课程（成员数必须为 0）。 */
    @DeleteMapping("/{courseId}")
    public Map<String, Object> delete(@PathVariable String courseId) {
        CurrentUser user = AuthContext.requireTeacher();
        courseService.delete(user.userId(), courseId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("deleted", true);
        body.put("courseId", courseId);
        return body;
    }
}
