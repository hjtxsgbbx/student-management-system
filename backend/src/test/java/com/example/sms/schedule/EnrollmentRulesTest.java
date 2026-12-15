package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class EnrollmentRulesTest extends ApiTestSupport {
    private static final String ENROLL = "/api/schedule/enroll/lab";
    private static final String QUEUE = "/api/schedule/waitlist/lab";
    private static final String MEMBERS = "/api/teacher/courses/lab/members";
    private String first;

    @BeforeEach
    void opening() throws Exception {
        first = studentToken();
        jdbc.update("INSERT INTO campus_term VALUES ('lab-term','实验学期','2020-01-01','2099-12-31')");
        jdbc.update("""
                INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                VALUES ('lab','LAB','实验课','t_01',CURRENT_TIMESTAMP)
                """);
        jdbc.update("INSERT INTO campus_offering VALUES ('lab','lab-term','LAB',2,1)");
    }

    private void queue(String... students) {
        for (String student : students) {
            jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES ('lab',?,CURRENT_TIMESTAMP)", student);
        }
    }

    private List<String> waiting() {
        return jdbc.queryForList("SELECT student_id FROM campus_waitlist WHERE course_id='lab' ORDER BY ticket", String.class);
    }

    private List<String> roster() {
        return jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id='lab' ORDER BY student_id", String.class);
    }

    private void apply(String token, String status) throws Exception {
        assertThat(ok(postReq(ENROLL, token, "{}")).path("status").asText()).isEqualTo(status);
    }

    @Test
    void availableSeatSkipsQueueAndRepeatedRequestsDoNotAddRows() throws Exception {
        apply(first, "ENROLLED");
        apply(first, "ENROLLED");
        assertThat(roster()).containsExactly("stu_0101");
        assertThat(waiting()).isEmpty();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE tab_name='enroll'", Integer.class)).isZero();
        assertThat(expect(409, deleteReq(QUEUE, first)).path("error").asText()).isEqualTo("WAITLIST_CHANGED");
        assertThat(roster()).containsExactly("stu_0101");
    }

    @Test
    void duplicateRequestKeepsTicketAndCancellationCannotUndoPromotion() throws Exception {
        apply(first, "ENROLLED");
        String second = login("s2026010102");
        apply(second, "WAITING");
        apply(login("s2026010103"), "WAITING");
        apply(second, "WAITING");
        assertThat(waiting()).containsExactly("stu_0102", "stu_0103");
        ok(deleteReq(ENROLL, first));
        expect(409, deleteReq(QUEUE, second));
        assertThat(roster()).containsExactly("stu_0102");
        assertThat(waiting()).containsExactly("stu_0103");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'wait-ok-%' AND recipient='stu_0102'",
                Integer.class)).isOne();
    }

    @Test
    void existingQueueGetsVacanciesInTicketOrderEvenWhenLockOrderDiffers() throws Exception {
        queue("stu_0103", "stu_0102");
        apply(first, "WAITING");
        assertThat(roster()).containsExactly("stu_0103");
        assertThat(waiting()).containsExactly("stu_0102", "stu_0101");
        assertThat(ok(postReq(QUEUE, teacherToken(), "{}")).path("promoted").asInt(-1)).isZero();
    }

    @Test
    void returningHeadGetsTheVacancyWithoutAnotherTicketOrNotification() throws Exception {
        queue("stu_0101", "stu_0102");
        apply(first, "ENROLLED");
        assertThat(waiting()).containsExactly("stu_0102");
        assertThat(roster()).containsExactly("stu_0101");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'wait-ok-%'",
                Integer.class)).isZero();
    }

    @Test
    void invalidHeadIsBlockedAndReapplicationGoesToTheTail() throws Exception {
        queue("stu_0103", "stu_0102");
        jdbc.update("UPDATE student SET class_id=NULL WHERE student_id='stu_0103'");
        apply(first, "WAITING");
        assertThat(roster()).containsExactly("stu_0102");
        assertThat(jdbc.queryForObject("SELECT blocked_reason FROM campus_waitlist WHERE student_id='stu_0103' AND course_id='lab'",
                String.class)).contains("班级");
        jdbc.update("UPDATE student SET class_id='cls_01' WHERE student_id='stu_0103'");
        apply(login("s2026010103"), "WAITING");
        assertThat(waiting()).containsExactly("stu_0101", "stu_0103");
    }

    @Test
    void staleTicketForCurrentMemberDoesNotConsumeVacancy() throws Exception {
        apply(first, "ENROLLED");
        jdbc.update("UPDATE campus_offering SET capacity=2 WHERE course_id='lab'");
        queue("stu_0101", "stu_0102");
        assertThat(ok(postReq(QUEUE, teacherToken(), "{}")).path("promoted").asInt()).isOne();
        assertThat(waiting()).isEmpty();
        assertThat(roster()).containsExactly("stu_0101", "stu_0102");
    }

    @Test
    void expiredTermKeepsExistingRosterAndAllowsWaitlistCancellationOnly() throws Exception {
        apply(first, "ENROLLED");
        String second = login("s2026010102");
        apply(second, "WAITING");
        jdbc.update("UPDATE campus_term SET ends_on='2021-01-01' WHERE term_id='lab-term'");
        for (var action : List.of(postReq(ENROLL, second, "{}"), deleteReq(ENROLL, first),
                postReq(QUEUE, teacherToken(), "{}"))) {
            assertThat(expect(409, action).path("error").asText()).isEqualTo("TERM_CLOSED");
        }
        assertThat(ok(deleteReq(QUEUE, second)).path("status").asText()).isEqualTo("CANCELLED");
        assertThat(roster()).containsExactly("stu_0101");
        assertThat(waiting()).isEmpty();
    }

    @Test
    void manualAndBulkChangesRespectQueueAndCapacity() throws Exception {
        String teacher = teacherToken();
        queue("stu_0101");
        assertThat(expect(409, postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0102\"}"))
                .path("error").asText()).isEqualTo("WAITLIST_FIRST");
        assertThat(expect(409, postReq(MEMBERS + ":bulk", teacher, "{\"classId\":\"cls_01\"}"))
                .path("error").asText()).isEqualTo("COURSE_FULL");
        assertThat(roster()).isEmpty();
        assertThat(waiting()).containsExactly("stu_0101");
    }

    @Test
    void nonMemberWithdrawalAndMissingClassNeverCreateHistory() throws Exception {
        expect(404, deleteReq(ENROLL, first));
        jdbc.update("UPDATE student SET class_id=NULL WHERE student_id='stu_0101'");
        assertThat(expect(409, postReq(ENROLL, first, "{}")).path("error").asText()).isEqualTo("ENROLLMENT_BLOCKED");
        assertThat(roster()).isEmpty();
        assertThat(waiting()).isEmpty();
    }
}
