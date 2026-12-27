package com.example.sms.schedule;

import com.example.sms.common.Times;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/schedule")
public class ScheduleController {
    private final ScheduleStore store;
    private final TimetableService timetable;
    private final AttendanceService attendance;
    private final EnrollmentService enrollment;

    ScheduleController(ScheduleStore store, TimetableService timetable,
                       AttendanceService attendance, EnrollmentService enrollment) {
        this.store = store;
        this.timetable = timetable;
        this.attendance = attendance;
        this.enrollment = enrollment;
    }

    @GetMapping
    ScheduleStore.Board board() {
        return store.board();
    }

    record SchoolClock(LocalDate today, LocalTime localTime) {}

    @GetMapping("/clock")
    ResponseEntity<SchoolClock> clock() {
        var now = Times.now();
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(new SchoolClock(now.toLocalDate(), now.toLocalTime()));
    }

    @GetMapping("/enroll")
    ScheduleStore.Catalog catalog(@RequestParam(defaultValue = "") String termId,
                                  @RequestParam(defaultValue = "") String q,
                                  @RequestParam(defaultValue = "") String courseId,
                                  @RequestParam(defaultValue = "1") int page,
                                  @RequestParam(defaultValue = "20") int size) {
        return store.catalog(termId.strip(), q.strip(), courseId.strip(), page, size);
    }

    @GetMapping("/enroll/{courseId}/sessions")
    List<ScheduleStore.Meeting> meetings(@PathVariable String courseId) {
        return store.meetings(courseId);
    }

    @PostMapping("/rooms")
    ScheduleStore.Room addRoom(@RequestBody TimetableService.RoomInput room) {
        return timetable.room(room);
    }

    @PostMapping("/sessions")
    TimetableService.Outcome create(@RequestBody TimetableService.Batch batch) {
        return timetable.create(batch);
    }

    @PostMapping("/suggestions")
    SlotFinder.Plan suggest(@RequestBody TimetableService.Search search) {
        return timetable.suggest(search);
    }

    @PutMapping("/sessions/{sessionId}")
    TimetableService.Outcome move(@PathVariable String sessionId, @RequestBody TimetableService.Move move) {
        return timetable.move(sessionId, move);
    }

    @GetMapping("/attendance/{sessionId}")
    AttendanceService.Roster roster(@PathVariable String sessionId) {
        return attendance.roster(sessionId);
    }

    @PostMapping("/attendance/{sessionId}")
    AttendanceService.Roster attend(@PathVariable String sessionId, @RequestBody AttendanceService.Action action) {
        return attendance.update(sessionId, action);
    }

    @PostMapping("/enroll/{courseId}")
    EnrollmentService.Result enroll(@PathVariable String courseId,
                                    @RequestParam(required = false) String replaceCourseId,
                                    @RequestParam(required = false) String expectedSourceTeacherId,
                                    @RequestParam(required = false) String expectedTargetTeacherId,
                                    @RequestParam(required = false) Integer expectedRevision,
                                    @RequestParam(required = false) String expectedCode,
                                    @RequestParam(required = false) String expectedTeacherId,
                                    @RequestParam(required = false) String expectedRosterVersion,
                                    @RequestParam(required = false) String expectedSourceRosterVersion) {
        return enrollment.enroll(courseId, replaceCourseId, expectedSourceTeacherId, expectedTargetTeacherId,
                new OfferingSnapshot(expectedRevision,expectedCode,expectedTeacherId), expectedRosterVersion,
                expectedSourceRosterVersion);
    }

    @DeleteMapping("/enroll/{courseId}")
    EnrollmentService.Result withdraw(@PathVariable String courseId,
                                      @RequestParam(required = false) String expectedRosterVersion) {
        return enrollment.withdraw(courseId, false, expectedRosterVersion);
    }

    @DeleteMapping("/waitlist/{courseId}")
    EnrollmentService.Result cancel(@PathVariable String courseId,
                                    @RequestParam(required = false) String expectedRosterVersion) {
        return enrollment.withdraw(courseId, true, expectedRosterVersion);
    }

    @PostMapping("/waitlist/{courseId}")
    EnrollmentService.Result promote(@PathVariable String courseId) {
        return enrollment.retry(courseId);
    }
}
