package com.example.sms.schedule;

import java.time.LocalDate;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** An explicit opening date can arrive without a roster or timetable change. */
@Component
class WaitlistRecheck {
    private static final Logger log = LoggerFactory.getLogger(WaitlistRecheck.class);
    private static final String INTERVAL = "${app.enrollment.waitlist-interval-millis:60000}";
    private static final int COURSES_PER_RUN = 16;
    private final JdbcTemplate jdbc;
    private final EnrollmentService enrollment;
    private String cursor = "";

    WaitlistRecheck(JdbcTemplate jdbc, EnrollmentService enrollment) {
        this.jdbc = jdbc;
        this.enrollment = enrollment;
    }

    @Scheduled(fixedDelayString = INTERVAL, initialDelayString = INTERVAL)
    public void run() {
        LocalDate today = LocalDate.now();
        // This unlocked query is only a hint. A second node may see exactly the same page.
        var courses = jdbc.queryForList("""
                SELECT o.course_id FROM campus_offering o JOIN campus_term t ON t.term_id=o.term_id
                WHERE o.course_id>? AND o.add_opens_on<=? AND t.ends_on>=?
                  AND (o.add_closes_on IS NULL OR o.add_closes_on>=?)
                  AND EXISTS (SELECT 1 FROM campus_waitlist w WHERE w.course_id=o.course_id AND w.blocked_reason IS NULL)
                  AND (SELECT COUNT(*) FROM course_member m WHERE m.course_id=o.course_id)
                      < LEAST(o.capacity,COALESCE((SELECT MIN(r.capacity) FROM campus_session s
                            JOIN campus_room r ON r.room_id=s.room_id WHERE s.course_id=o.course_id),o.capacity))
                ORDER BY o.course_id LIMIT ?
                """, String.class, cursor, today, today, today, COURSES_PER_RUN);
        // Move past failed courses and long queues so later courses still get a turn.
        cursor = courses.size() == COURSES_PER_RUN ? courses.get(courses.size() - 1) : "";
        for (String courseId : courses) {
            try {
                enrollment.recheckOpening(courseId);
            } catch (RuntimeException ex) {
                log.error("Waitlist check rolled back for course {}. Will retry on a later pass.", courseId, ex);
            }
        }
    }
}
