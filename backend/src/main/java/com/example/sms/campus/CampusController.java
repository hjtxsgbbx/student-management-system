package com.example.sms.campus;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.common.Role;
import com.example.sms.course.CourseName;
import org.hibernate.validator.constraints.CodePointLength;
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
    public Map<String,Object> overview(@RequestParam(defaultValue="") String termId,
                                       @RequestParam(defaultValue="") String courseId,
                                       @RequestParam(defaultValue="") String category,
                                       @RequestParam(defaultValue="1") int page,
                                       @RequestParam(defaultValue="50") int size,
                                       @RequestParam(required=false) LocalDate day) {
        CurrentUser user=AuthContext.require();
        if (user.role()!=Role.ADMIN && (!termId.isBlank() || !courseId.isBlank() || !category.isBlank()
                || page!=1 || size!=50 || day!=null)) throw AuthContext.forbidden();
        var result=dashboard.overview(user,termId,courseId,category,page,size,day);
        if (user.role()==Role.ADMIN) result.put("parallelSections",office.allowsParallelSections());
        return result;
    }

    @GetMapping("/history")
    public Map<String,Object> history(@RequestParam(defaultValue="log") String kind,
                                     @RequestParam(defaultValue="") String q,
                                     @RequestParam(required=false) LocalDate start,
                                     @RequestParam(required=false) LocalDate end,
                                     @RequestParam(defaultValue="1") int page,
                                     @RequestParam(defaultValue="25") int size) {
        admin();
        return dashboard.history(kind,q,start,end,page,size);
    }

    @GetMapping("/notices")
    public Map<String,Object> notices(@RequestParam(defaultValue="") String q,
                                      @RequestParam(defaultValue="false") boolean unreadOnly,
                                      @RequestParam(defaultValue="1") int page,
                                      @RequestParam(defaultValue="25") int size) {
        return inbox.page(AuthContext.require(), q, unreadOnly, page, size);
    }

    @PostMapping("/notices/{id}/read")
    public Map<String,Boolean> read(@PathVariable String id) {
        inbox.markRead(AuthContext.require(), id);
        return Map.of("read", true);
    }

    @GetMapping("/directory")
    public Map<String,Object> directory(@RequestParam(defaultValue="") String q,
                                        @RequestParam(defaultValue="1") int page,
                                        @RequestParam(defaultValue="50") int size) {
        admin();
        return dashboard.directory(q,page,size);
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
                    @NotBlank @CodePointLength(max=CourseName.MAX_CODE_POINTS, message="课程名称最多 100 个字符") String name,
                    @NotNull @Min(1) @Max(5000) Integer capacity,
                    @NotNull @Digits(integer=3,fraction=1) @DecimalMin("0.1") BigDecimal credits,
                    @Size(max=32) String existingId, String coverKey,
                    LocalDate addOpensOn, LocalDate addClosesOn, LocalDate dropClosesOn) {
        Offering {
            // An existing course's name is an exact concurrency check, not an edit.
            if (existingId == null || existingId.isBlank()) name = CourseName.trim(name);
        }
    }

    @PostMapping("/offerings")
    public Map<String,String> offering(@Valid @RequestBody Offering input) {
        return Map.of("courseId", office.offer(admin(), input));
    }

    record OfferingEdit(@NotBlank @Size(max=32) String expectedTeacherId, @NotNull @Min(0) Integer revision,
                        @NotBlank @Pattern(regexp="[A-Z0-9-]{2,20}") String code,
                        @NotBlank @CodePointLength(max=CourseName.MAX_CODE_POINTS, message="课程名称最多 100 个字符") String name,
                        @Min(value=1,message="选课容量至少为 1 人") @Max(value=5000,message="选课容量不能超过 5000 人")
                        @Digits(integer=4,fraction=0,message="选课容量须为 1 至 5000 的整数") BigDecimal capacity,
                        LocalDate addOpensOn, LocalDate addClosesOn, LocalDate dropClosesOn) {
        OfferingEdit {
            name = CourseName.trim(name);
        }
    }

    @PutMapping("/offerings/{id}")
    public Map<String,Integer> editOffering(@PathVariable String id, @Valid @RequestBody OfferingEdit input) {
        return Map.of("revision", office.editOffering(admin(),id,input));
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

    @DeleteMapping("/programs/{classId}")
    public Map<String,Boolean> release(@PathVariable String classId, @RequestParam String faculty,
                                       @RequestParam String major, @RequestParam int year) {
        office.release(admin(), classId, faculty, major, year);
        return Map.of("removed",true);
    }

    record Transfer(@NotBlank @Size(max=32) String classId, @NotBlank @Size(max=32) String expectedClassId,
                    @NotBlank @Size(max=240) String reason) {}

    @PostMapping("/students/{id}/transfer")
    public Map<String,Object> transfer(@PathVariable String id, @Valid @RequestBody Transfer input) {
        return office.transfer(admin(), id, input);
    }
}
