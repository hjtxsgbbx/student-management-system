package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import java.time.LocalDate;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

// Each request must commit or roll back before we inspect both rosters and the leave archive.
@TestPropertySource(properties =
        "spring.datasource.url=jdbc:h2:mem:section_switch;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE")
@DirtiesContext
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class SectionSwitchTest extends ApiTestSupport {
    private static final String ENROLL = "/api/schedule/enroll/";
    private String source;
    private String target;
    private String change;
    private String first;

    private void prepare(String key, int day, int capacity) throws Exception {
        source = key + "-a";
        target = key + "-b";
        change = ENROLL + target + "?replaceCourseId=" + source
                + "&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02";
        jdbc.update("INSERT INTO campus_term VALUES (?,?,'2020-01-01','2099-12-31')", key, key);
        jdbc.update("""
                INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                VALUES (?,?,'实验课','t_01',CURRENT_TIMESTAMP),(?,?,'实验课','t_02',CURRENT_TIMESTAMP)
                """, source, source, target, target);
        jdbc.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
                VALUES (?,?,'LAB',2,?),(?,?,'lab',2,1)
                """, source, key, capacity, target, key);
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES (?,?,'rm_a','CLASS',?,'09:00','10:00')
                """, source, source, LocalDate.of(2035, 3, day));
        first = studentToken();
        ok(postReq(ENROLL + source, first, "{}"));
        requestLeave("stu_0101");
    }

    private void requestLeave(String student) {
        jdbc.update("""
                INSERT INTO campus_attendance(session_id,student_id,leave_status,leave_reason)
                VALUES (?,?,'PENDING','校外调研')
                """, source, student);
    }

    private List<String> members(String course) {
        return jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=? ORDER BY student_id",
                String.class, course);
    }

    private List<Long> tickets(String course) {
        return jdbc.queryForList("SELECT ticket FROM campus_waitlist WHERE course_id=? AND blocked_reason IS NULL ORDER BY ticket",
                Long.class, course);
    }

    private List<String> leaves() {
        return jdbc.queryForList("SELECT student_id FROM campus_attendance WHERE session_id=? AND leave_status='PENDING'",
                String.class, source);
    }

    private List<String> archived() {
        return jdbc.queryForList("SELECT student_id FROM campus_leave_archive WHERE session_id=? AND leave_reason='校外调研'",
                String.class, source);
    }

    private int notices(long ticket) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key=?", Integer.class, "wait-ok-" + ticket);
    }

    @Test
    void filteredTargetIncludesOnlyMySourceAndRequiresExplicitConfirmation() throws Exception {
        prepare("catalog", 1, 1);
        String query = "/api/schedule/enroll?size=1&q=" + target;
        var catalog = ok(getReq(query, first));
        assertThat(catalog.path("total").asInt()).isOne();
        var from = catalog.path("switchSources").path(target);
        assertThat(from.path("courseId").asText()).isEqualTo(source);
        assertThat(from.path("teacher").asText()).isNotBlank();
        assertThat(ok(getReq(query, login("s2026010102"))).path("switchSources")).isEmpty();
        expect(409, postReq(ENROLL + target, first, "{}"));
        expect(403, postReq(change, teacherToken(), "{}"));
        ok(postReq(change, first, "{}"));
        expect(409, postReq(change, first, "{}"));
        assertThat(members(target)).containsExactly("stu_0101");
    }

    @Test
    void targetQueueHasPriorityEvenWhenItsHeadIsWaitingInBothSections() throws Exception {
        prepare("shared", 8, 1);
        jdbc.update("""
                INSERT INTO campus_waitlist(course_id,student_id,queued_at)
                VALUES (?,'stu_0102',CURRENT_TIMESTAMP),(?,'stu_0102',CURRENT_TIMESTAMP)
                """, target, source);
        var ahead = tickets(target);
        var other = tickets(source);
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("SWITCH_UNAVAILABLE");
        assertThat(tickets(target)).isEqualTo(ahead);
        assertThat(tickets(source)).isEqualTo(other);
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(members(target)).isEmpty();
        assertThat(leaves()).containsExactly("stu_0101");
        assertThat(notices(other.get(0))).isZero();
    }

    @Test
    void incompatibleLegacyCreditsCannotBeSwitched() throws Exception {
        prepare("credits", 9, 1);
        jdbc.update("UPDATE campus_offering SET credits=3 WHERE course_id=?", target);
        var catalog = ok(getReq("/api/schedule/enroll?q=" + target, first));
        assertThat(catalog.path("switchSources").has(target)).isFalse();
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("SWITCH_CHANGED");
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(leaves()).containsExactly("stu_0101");
    }

    @Test
    void confirmingAnOldTeacherPairNeverGivesAwayTheSourceSeat() throws Exception {
        prepare("handoff", 10, 1);
        String old = ENROLL + target + "?replaceCourseId=" + source;
        expect(409, postReq(old, first, "{}"));
        expect(409, postReq(change.replace("=t_02", "=t_03"), first, "{}"));
        expect(409, postReq(change.replace("=t_01", "=t_03"), first, "{}"));
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(leaves()).containsExactly("stu_0101");
        assertThat(members(target)).isEmpty();
    }

    @Test
    void successReleasesOnlySourceAndPromotesInTicketOrder() throws Exception {
        prepare("transfer", 2, 1);
        ok(postReq(ENROLL + source, login("s2026010103"), "{}"));
        ok(postReq(ENROLL + source, login("s2026010102"), "{}"));
        var waiting = tickets(source);
        assertThat(ok(postReq(change, first, "{}")).path("status").asText()).isEqualTo("SWITCHED");
        assertThat(members(source)).containsExactly("stu_0103");
        assertThat(members(target)).containsExactly("stu_0101");
        assertThat(leaves()).isEmpty();
        assertThat(archived()).containsExactly("stu_0101");
        assertThat(tickets(source)).containsExactly(waiting.get(1));
        assertThat(notices(waiting.get(0))).isOne();
    }

    @Test
    void fullOrQueuedTargetRollsBackPromotionLeaveAndNoticesWithoutJoiningTheQueue() throws Exception {
        prepare("queued", 3, 1);
        ok(postReq(ENROLL + source, login("s2026010102"), "{}"));
        String other = login("s2026010103");
        ok(postReq(ENROLL + target, other, "{}"));
        var waiting = tickets(source);
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("SWITCH_UNAVAILABLE");
        assertThat(tickets(target)).isEmpty();
        assertThat(members(target)).containsExactly("stu_0103");
        ok(deleteReq(ENROLL + target, other));
        jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES (?,'stu_0103',CURRENT_TIMESTAMP)", target);
        var ahead = tickets(target);
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("SWITCH_UNAVAILABLE");
        assertThat(members(target)).isEmpty();
        assertThat(tickets(target)).isEqualTo(ahead);
        assertThat(notices(ahead.get(0))).isZero();
        assertThat(tickets(source)).isEqualTo(waiting);
        assertThat(notices(waiting.get(0))).isZero();
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(leaves()).containsExactly("stu_0101");
        assertThat(archived()).isEmpty();
    }

    @Test
    void conflictWithAnotherExamLeavesTheOriginalSeatAndApplicationIntact() throws Exception {
        prepare("exam", 4, 1);
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                SELECT ?,?,'rm_b','CLASS',session_date,starts_at,ends_at FROM campus_session WHERE session_id='exam_01'
                """, target, target);
        var conflict = expect(409, postReq(change, first, "{}"));
        assertThat(conflict.path("error").asText()).isEqualTo("ENROLLMENT_BLOCKED");
        assertThat(conflict.path("message").asText()).contains("时间冲突");
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(leaves()).containsExactly("stu_0101");
        assertThat(archived()).isEmpty();
        assertThat(members(target)).isEmpty();
        assertThat(tickets(target)).isEmpty();
    }

    @Test
    void rejectsMissingStaleUnrelatedOrClosedSourceAndClosedDestination() throws Exception {
        prepare("scope", 5, 1);
        expect(409, postReq(change, login("s2026010102"), "{}"));
        expect(409, postReq(ENROLL + source + "?replaceCourseId=" + source, first, "{}"));
        expect(409, postReq(ENROLL + target + "?replaceCourseId=", first, "{}"));
        jdbc.update("UPDATE campus_offering SET subject_code='OTHER' WHERE course_id=?", target);
        expect(409, postReq(change, first, "{}"));
        jdbc.update("UPDATE campus_offering SET subject_code='LAB',term_id='term_autumn' WHERE course_id=?", target);
        expect(409, postReq(change, first, "{}"));
        jdbc.update("UPDATE campus_offering SET term_id='scope',add_closes_on='2020-01-01' WHERE course_id=?", target);
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("ADD_CLOSED");
        jdbc.update("UPDATE campus_offering SET add_closes_on=NULL WHERE course_id=?", target);
        jdbc.update("UPDATE campus_offering SET drop_closes_on='2020-01-01' WHERE course_id=?", source);
        assertThat(expect(409, postReq(change, first, "{}")).path("error").asText()).isEqualTo("DROP_CLOSED");
        assertThat(members(source)).containsExactly("stu_0101");
        assertThat(leaves()).containsExactly("stu_0101");
        assertThat(members(target)).isEmpty();
    }

    @Test
    void twoSwitchesCompetingForOneSeatLeaveTheLoserAndTheirLeaveInTheSource() throws Exception {
        prepare("race", 6, 2);
        String second = login("s2026010102");
        ok(postReq(ENROLL + source, second, "{}"));
        requestLeave("stu_0102");
        var start = new CountDownLatch(1);
        var pool = Executors.newFixedThreadPool(2);
        try {
            var jobs = List.of(first, second).stream().map(token -> pool.submit(() -> {
                start.await();
                return postReq(change, token, "{}").andReturn().getResponse().getStatus();
            })).toList();
            start.countDown();
            assertThat(List.of(jobs.get(0).get(15, TimeUnit.SECONDS), jobs.get(1).get(15, TimeUnit.SECONDS)))
                    .containsExactlyInAnyOrder(200, 409);
            assertThat(members(source)).hasSize(1).isEqualTo(leaves());
            assertThat(members(target)).hasSize(1).isEqualTo(archived());
            assertThat(members(source)).doesNotContainAnyElementsOf(members(target));
            assertThat(tickets(target)).isEmpty();
        } finally {
            pool.shutdownNow();
        }
    }
}
