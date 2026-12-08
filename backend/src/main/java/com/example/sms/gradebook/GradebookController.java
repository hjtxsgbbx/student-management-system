package com.example.sms.gradebook;

import com.example.sms.auth.AuthContext;
import java.util.List;
import java.util.Map;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/teacher")
public class GradebookController {
    private static final String SHEET = "/courses/{courseId}/scoresheets/{groupId}";
    private final GradebookService service;

    public GradebookController(GradebookService service) { this.service = service; }

    @GetMapping("/gradebook")
    public Map<String, List<GroupSummary>> board() {
        return Map.of("groups", service.board(AuthContext.requireTeacher().userId()));
    }

    public record FeedbackInput(String note, Integer version) {}

    @PutMapping(SHEET + "/feedback/{studentId}")
    public Map<String, Integer> feedback(@PathVariable String courseId, @PathVariable String groupId,
                                         @PathVariable String studentId, @RequestBody FeedbackInput input) {
        int version = service.feedback(AuthContext.requireTeacher().userId(), courseId, groupId, studentId,
                input.note(), input.version());
        return Map.of("version", version);
    }

    @GetMapping(SHEET + "/export")
    public ResponseEntity<byte[]> export(@PathVariable String courseId, @PathVariable String groupId) {
        byte[] csv = service.export(AuthContext.requireTeacher().userId(), courseId, groupId);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"grades-" + groupId + ".csv\"")
                .contentType(MediaType.parseMediaType("text/csv;charset=UTF-8")).body(csv);
    }
}
