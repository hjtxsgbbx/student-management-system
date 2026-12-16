package com.example.sms.campus;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.common.Role;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class CourseBatchController {
    private final CourseBatchService batches;

    public CourseBatchController(CourseBatchService batches) {
        this.batches = batches;
    }

    // Keep numbers as entered so one malformed decimal cannot hide errors on other rows.
    record Row(String code, String name, String credits, String capacity, String sourceId, Integer revision) {}
    record Batch(List<Row> rows, String termId, String teacherId, LocalDate addOpensOn,
                 LocalDate addClosesOn, LocalDate dropClosesOn) {}

    private static CurrentUser admin() {
        var user = AuthContext.require();
        if (user.role() != Role.ADMIN) throw AuthContext.forbidden();
        return user;
    }

    @PostMapping("/api/teacher/courses/batch/preview")
    public CourseBatchService.Result previewCourses(@RequestBody Batch input) {
        return batches.process(AuthContext.requireTeacher(), input, false);
    }

    @PostMapping("/api/teacher/courses/batch")
    public CourseBatchService.Result createCourses(@RequestBody Batch input) {
        return batches.process(AuthContext.requireTeacher(), input, true);
    }

    @GetMapping("/api/campus/offerings/batch/sources")
    public Map<String, Object> sources(@RequestParam String termId,
                                       @RequestParam(defaultValue="1") int page,
                                       @RequestParam(defaultValue="20") int size) {
        admin();
        return batches.sources(termId, page, size);
    }

    @PostMapping("/api/campus/offerings/batch/preview")
    public CourseBatchService.Result previewOfferings(@RequestBody Batch input) {
        return batches.process(admin(), input, false);
    }

    @PostMapping("/api/campus/offerings/batch")
    public CourseBatchService.Result createOfferings(@RequestBody Batch input) {
        return batches.process(admin(), input, true);
    }
}
