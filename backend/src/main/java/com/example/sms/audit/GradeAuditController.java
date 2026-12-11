package com.example.sms.audit;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/teacher/audit")
public class GradeAuditController {
    private final GradeAuditService service;

    public GradeAuditController(GradeAuditService service) {
        this.service = service;
    }

    @GetMapping
    public GradeAuditPage list(@RequestParam(required = false) String courseId,
                               @RequestParam(required = false) String action,
                               @RequestParam(required = false) String q,
                               @RequestParam(required = false) Integer page,
                               @RequestParam(required = false) Integer pageSize) {
        return service.list(courseId, action, q, page, pageSize);
    }
}
