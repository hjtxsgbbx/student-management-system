package com.example.sms.campus;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.common.Role;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Map;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/campus")
public class CampusController {
    private final CampusOffice office;
    private final CampusInbox inbox;
    private final CampusDashboard dashboard;

    public CampusController(CampusOffice office, CampusInbox inbox, CampusDashboard dashboard) {
        this.office = office;
        this.inbox = inbox;
        this.dashboard = dashboard;
    }

    private static CurrentUser admin() {
        var user = AuthContext.require();
        if (user.role() != Role.ADMIN) throw AuthContext.forbidden();
        return user;
    }

    @GetMapping("/overview")
    public Map<String,Object> overview() {
        return dashboard.overview(AuthContext.require());
    }

    @PostMapping("/notices/{id}/read")
    public Map<String,Boolean> read(@PathVariable String id) {
        inbox.markRead(AuthContext.require(), id);
        return Map.of("read", true);
    }

    @GetMapping("/directory")
    public Map<String,Object> directory(@RequestParam(defaultValue="") String q) {
        admin();
        return dashboard.directory(q);
    }

    record Staff(@NotBlank @Pattern(regexp="[A-Za-z][A-Za-z0-9._-]{2,39}") String login,
                 @NotBlank @Size(max=64) String name, @NotBlank @Size(max=64) String department) {}

    @PostMapping("/teachers")
    public Map<String,Object> staff(@Valid @RequestBody Staff input) {
        return office.staff(admin(), input);
    }

    record State(@NotNull Boolean enabled) {}

    @PutMapping("/teachers/{id}/state")
    public Map<String,Boolean> state(@PathVariable String id, @Valid @RequestBody State input) {
        office.state(admin(), id, input.enabled());
        return Map.of("enabled", input.enabled());
    }

    record Term(@NotBlank @Size(max=60) String title, @NotNull LocalDate start, @NotNull LocalDate end) {}

    @PostMapping("/terms")
    public Map<String,String> term(@Valid @RequestBody Term input) {
        return Map.of("termId", office.term(admin(), input));
    }

    record Offering(@NotBlank @Size(max=32) String termId, @NotBlank @Size(max=32) String teacherId,
                    @NotBlank @Pattern(regexp="[A-Z0-9-]{2,20}") String code,
                    @NotBlank @Size(max=100) String name,
                    @NotNull @Min(1) @Max(5000) Integer capacity,
                    @NotNull @Digits(integer=3,fraction=1) @DecimalMin("0.1") BigDecimal credits,
                    @Size(max=32) String existingId, String coverKey) {}

    @PostMapping("/offerings")
    public Map<String,String> offering(@Valid @RequestBody Offering input) {
        return Map.of("courseId", office.offer(admin(), input));
    }

    record Handoff(@NotBlank @Size(max=32) String from, @NotBlank @Size(max=32) String to) {}

    @PostMapping("/courses/{id}/handoff")
    public Map<String,Boolean> handoff(@PathVariable String id, @Valid @RequestBody Handoff input) {
        office.handoff(admin(), id, input);
        return Map.of("changed",true);
    }

    record Program(@NotBlank @Size(max=80) String faculty, @NotBlank @Size(max=80) String major,
                   @NotNull @Min(1900) @Max(2200) Integer year) {}

    @PutMapping("/programs/{classId}")
    public Map<String,Boolean> program(@PathVariable String classId, @Valid @RequestBody Program input) {
        office.program(admin(),classId,input);
        return Map.of("saved",true);
    }

    record Transfer(@NotBlank @Size(max=32) String classId, @NotBlank @Size(max=32) String expectedClassId,
                    @NotBlank @Size(max=240) String reason) {}

    @PostMapping("/students/{id}/transfer")
    public Map<String,Object> transfer(@PathVariable String id, @Valid @RequestBody Transfer input) {
        return office.transfer(admin(), id, input);
    }
}
