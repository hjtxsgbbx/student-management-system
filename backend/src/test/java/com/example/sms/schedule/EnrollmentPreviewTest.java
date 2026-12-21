package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

// Commit each request separately to exercise schedule changes between reading and submitting.
@TestPropertySource(properties =
        "spring.datasource.url=jdbc:h2:mem:enrollment_preview;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE")
@DirtiesContext
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class EnrollmentPreviewTest extends ApiTestSupport {
    private static final String CATALOG = "/api/schedule/enroll";

    private void open(String key, String subject) {
        jdbc.update("UPDATE campus_term SET ends_on='2099-12-31' WHERE term_id='term_autumn'");
        jdbc.update("""
                INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                VALUES (?,?,?,'t_02',CURRENT_TIMESTAMP)
                """, key, "section-" + key, key);
        jdbc.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
                VALUES (?,'term_autumn',?,4,1)
                """, key, subject);
    }

    private void lesson(String key, String date, String start, String end) {
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES (?,?,'rm_b','CLASS',?,?,?)
                """, key + date, key, date, start, end);
    }

    private JsonNode catalog(String key, String token) throws Exception {
        return ok(getReq(CATALOG + "?size=1&q=section-" + key, token));
    }

    @Test
    void onlyTheApplicantSeesOverlappingClassesAndExamsByTeachingWeek() throws Exception {
        open("span", "SPAN");
        lesson("span", "2026-12-14", "09:30", "10:45");
        lesson("span", "2026-12-15", "13:00", "14:00"); // touches but does not overlap
        lesson("span", "2027-01-08", "08:30", "09:30");
        open("span-more", "AAA");
        var student = studentToken();
        var first = catalog("span", student);
        assertThat(first.at("/courses/0/courseId").asText()).isEqualTo("span-more");
        String exact = CATALOG + "?size=1&courseId=span";
        var result = ok(getReq(exact, student));
        assertThat(result.path("total").asInt()).isOne();
        assertThat(ok(getReq(exact, teacherToken())).path("total").asInt(-1)).isZero();
        assertThat(ok(getReq(CATALOG + "?courseId=SPAN", student)).path("total").asInt(-1)).isZero();
        assertThat(result.at("/courses/0/sectionCode").asText()).isEqualTo("section-span");
        assertThat(result.path("previews").size()).isOne();
        var conflicts = result.at("/previews/span/conflicts");
        assertThat(conflicts.size()).isEqualTo(2);
        // The term begins on Tuesday Sep 1, so Monday Dec 14 is already week 16.
        assertThat(conflicts.at("/0/week").asInt()).isEqualTo(16);
        assertThat(conflicts.at("/0/date").asText()).isEqualTo("2026-12-14");
        assertThat(conflicts.at("/0/start").asText()).startsWith("09:30");
        assertThat(conflicts.at("/0/end").asText()).startsWith("10:30");
        assertThat(conflicts.at("/1/week").asInt()).isEqualTo(19);
        assertThat(conflicts.at("/1/otherKind").asText()).isEqualTo("EXAM");
        assertThat(conflicts.at("/1/otherCode").asText()).isEqualTo("JAVA2026A");
        var other = ok(getReq(exact, login("s2026010301"))).at("/previews/span/conflicts");
        assertThat(other.isArray()).isTrue();
        assertThat(other).isEmpty();
        assertThat(ok(getReq(exact, teacher2Token())).path("previews")).isEmpty();
        assertThat(ok(getReq(exact, login("admin01"))).path("previews")).isEmpty();
    }

    @Test
    void estimatesOnlyActiveTicketsAndKeepsAnExistingPosition() throws Exception {
        open("wait", "WAIT");
        String student = studentToken();
        String route = CATALOG + "/wait";
        ok(postReq(route, login("s2026010102"), "{}"));
        jdbc.update("""
                INSERT INTO campus_waitlist(course_id,student_id,queued_at,blocked_reason)
                VALUES ('wait','stu_0103',CURRENT_TIMESTAMP,'已阻塞'),('wait','stu_0104',CURRENT_TIMESTAMP,NULL)
                """);
        var before = catalog("wait", student);
        assertThat(before.at("/previews/wait/estimatedPosition").asInt()).isEqualTo(2);
        assertThat(before.toString()).doesNotContain("stu_0103", "stu_0104", "已阻塞");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='wait'", Integer.class))
                .isEqualTo(2);
        assertThat(ok(postReq(route, student, "{}")).path("status").asText()).isEqualTo("WAITING");
        var after = catalog("wait", student);
        assertThat(after.at("/courses/0/position").asInt()).isEqualTo(2);
        assertThat(after.at("/previews/wait/estimatedPosition").asInt()).isZero();
    }

    @Test
    void switchingExcludesOnlyTheSourceAndCountsOnlyMyUnmarkedLeave() throws Exception {
        open("swap", "JAVA2026A");
        lesson("swap", "2026-12-14", "09:15", "10:00");
        jdbc.update("""
                INSERT INTO campus_attendance(session_id,student_id,leave_status,leave_reason)
                VALUES ('class_01','stu_0101','PENDING','私人原因'),('class_01','stu_0102','APPROVED','他人原因')
                """);
        String student = studentToken();
        var result = catalog("swap", student);
        assertThat(result.at("/switchSources/swap/sectionCode").asText()).isEqualTo("JAVA2026A");
        assertThat(result.at("/previews/swap/conflicts")).isEmpty();
        assertThat(result.at("/previews/swap/affectedLeaves").asInt()).isOne();
        assertThat(result.toString()).doesNotContain("私人原因", "他人原因");
        jdbc.update("UPDATE score SET score=89.5 WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'");
        var blocked = catalog("swap", student).at("/previews/swap");
        assertThat(blocked.path("blockedReason").asText()).contains("原班");
        assertThat(blocked.toString()).doesNotContain("89.5");
        jdbc.update("UPDATE score SET score=NULL WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'");
        lesson("swap", "2026-12-15", "14:15", "14:45");
        var conflict = catalog("swap", student).at("/previews/swap/conflicts");
        assertThat(conflict.size()).isOne();
        assertThat(conflict.at("/0/otherCode").asText()).isEqualTo("WEB-101");
        var rejected = expect(409, postReq(CATALOG + "/swap?replaceCourseId=crs_01"
                + "&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02", student, "{}"));
        assertThat(rejected.path("error").asText()).isEqualTo("ENROLLMENT_BLOCKED");
        assertThat(catalog("swap", student).at("/previews/swap/affectedLeaves").asInt()).isOne();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='swap'", Integer.class))
                .isZero();
    }

    @Test
    void newExamClashAfterPreviewRejectsAdmissionWithoutTakingASeatOrTicket() throws Exception {
        open("late", "LATE");
        String student = studentToken();
        assertThat(catalog("late", student).at("/previews/late/conflicts")).isEmpty();
        lesson("late", "2027-01-08", "10:15", "11:00");
        assertThat(expect(409, postReq(CATALOG + "/late", student, "{}")).path("error").asText())
                .isEqualTo("ENROLLMENT_BLOCKED");
        var latest = catalog("late", student);
        assertThat(latest.at("/previews/late/conflicts/0/week").asInt()).isEqualTo(19);
        assertThat(latest.at("/courses/0/enrolled").asInt()).isZero();
        assertThat(latest.at("/courses/0/waiting").asInt()).isZero();
    }
}
