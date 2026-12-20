package com.example.sms.lessons;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/lessons")
public class LessonController {
    private final LessonService service;

    LessonController(LessonService service) {
        this.service = service;
    }

    @GetMapping("/growth/archive")
    LessonGrowth.Archive growth(@RequestParam(required=false) String term) {
        return service.growth(term);
    }

    @GetMapping("/course/{courseId}")
    LessonAccess.Index index(@PathVariable String courseId) {
        return service.index(courseId);
    }

    @GetMapping("/{sessionId}")
    Object detail(@PathVariable String sessionId) {
        return service.detail(sessionId);
    }

    @PutMapping("/{sessionId}")
    LessonService.TeacherPage edit(@PathVariable String sessionId, @RequestBody LessonService.Edit edit) {
        return service.edit(sessionId,edit);
    }

    @PutMapping("/{sessionId}/study")
    LessonService.StudentPage respond(@PathVariable String sessionId, @RequestBody LessonStudy.Action action) {
        return service.respond(sessionId,action);
    }

    @GetMapping("/{sessionId}/work")
    LessonWork.Inbox work(@PathVariable String sessionId, @RequestParam(defaultValue="1") int page) {
        return service.inbox(sessionId,page);
    }

    @GetMapping("/{sessionId}/work/{workId}")
    java.util.List<LessonWork.Work> history(@PathVariable String sessionId, @PathVariable String workId) {
        return service.history(sessionId,workId);
    }

    @PutMapping("/{sessionId}/work/{workId}")
    LessonWork.Inbox review(@PathVariable String sessionId, @PathVariable String workId,
                            @RequestParam(defaultValue="1") int page, @RequestBody LessonWork.Review review) {
        return service.review(sessionId,workId,page,review);
    }
}
