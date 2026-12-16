package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.example.sms.ApiTestSupport;
import com.example.sms.campus.CampusInbox;
import java.time.LocalDate;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.CannotAcquireLockException;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronizationManager;

@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:waitlist_recheck;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE",
        "app.enrollment.waitlist-interval-millis=3600000"
})
@DirtiesContext
class WaitlistRecheckTest extends ApiTestSupport {
    @Autowired EnrollmentService enrollment;
    @MockitoSpyBean EnrollmentGuard guard;
    @MockitoSpyBean CampusInbox inbox;
    private final LocalDate today = LocalDate.now();

    private void offering(String id, int capacity, String... students) {
        jdbc.update("INSERT INTO campus_term VALUES (?,?,?,?)", id, id, today.minusDays(30), today.plusDays(30));
        jdbc.update("""
                INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                VALUES (?,?,?,'t_01',CURRENT_TIMESTAMP)
                """, id, id, id);
        jdbc.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity,add_opens_on)
                VALUES (?,?,?,2,?,?)
                """, id, id, id, capacity, today.minusDays(2));
        for (String student : students) {
            jdbc.update("INSERT INTO campus_waitlist(course_id,student_id,queued_at) VALUES (?,?,CURRENT_TIMESTAMP)",
                    id, student);
        }
    }

    private List<String> roster(String id) {
        return jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=? ORDER BY student_id", String.class, id);
    }

    private List<String> waiting(String id) {
        return jdbc.queryForList("SELECT student_id FROM campus_waitlist WHERE course_id=? ORDER BY ticket", String.class, id);
    }

    private long ticket(String courseId, String studentId) {
        return jdbc.queryForObject("SELECT ticket FROM campus_waitlist WHERE course_id=? AND student_id=?",
                Long.class, courseId, studentId);
    }

    private List<String> recipients(String key) {
        return jdbc.queryForList("SELECT recipient FROM campus_notice WHERE event_key=?", String.class, key);
    }

    @Test
    void queuedStudentCannotBeDeletedBeforeCancellingEvenABlockedTicket() throws Exception {
        String teacher = teacherToken();
        var created = expect(201, postReq("/api/student-accounts", teacher,
                "{\"name\":\"候补生\",\"sno\":\"2026990101\",\"classId\":\"cls_01\"}"));
        String id = created.path("studentId").asText();
        offering("pending", 1, id);
        String path = "/api/students/" + id;
        assertThat(expect(409, deleteReq(path, teacher)).path("error").asText()).isEqualTo("STUDENT_WAITLISTED");
        jdbc.update("UPDATE campus_waitlist SET blocked_reason='待重试' WHERE course_id='pending'");
        expect(409, deleteReq(path, teacher));
        assertThat(waiting("pending")).containsExactly(id);
        ok(deleteReq("/api/schedule/waitlist/pending", login("s2026990101")));
        ok(deleteReq(path, teacher));
        expect(201, postReq("/api/student-accounts", teacher,
                "{\"name\":\"另一人\",\"sno\":\"2026990201\",\"classId\":\"cls_01\"}"));
        new WaitlistRecheck(jdbc, enrollment).run();
        assertThat(roster("pending")).isEmpty();
    }

    @Test
    void legacyOrphanTicketCannotBeInheritedByNewAccount() throws Exception {
        offering("legacy", 1, "stu_9901");
        var created = expect(201, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"新同学\",\"sno\":\"2026990201\",\"classId\":\"cls_01\"}"));
        assertThat(created.path("studentId").asText()).isNotEqualTo("stu_9901");
        new WaitlistRecheck(jdbc, enrollment).run();
        assertThat(roster("legacy")).isEmpty();
    }

    @Test
    void ticketFromBeforeCurrentAccountIsQuarantinedWithoutNotifyingTheNewOwner() {
        offering("orphan", 1, "stu_0102", "stu_0103");
        jdbc.update("UPDATE campus_waitlist SET queued_at='2010-01-01' WHERE course_id='orphan' AND student_id='stu_0102'");
        jdbc.update("""
                UPDATE campus_waitlist SET queued_at=(SELECT created_at FROM student WHERE student_id='stu_0103')
                WHERE course_id='orphan' AND student_id='stu_0103'
                """);
        long orphan = ticket("orphan", "stu_0102");
        new WaitlistRecheck(jdbc, enrollment).run();
        assertThat(roster("orphan")).containsExactly("stu_0103");
        assertThat(recipients("wait-ok-" + orphan)).isEmpty();
        assertThat(recipients("wait-fail-" + orphan)).isEmpty();
        assertThat(jdbc.queryForObject("SELECT blocked_reason FROM campus_waitlist WHERE ticket=?", String.class, orphan))
                .contains("身份");
    }

    @Test
    void firstAndLastDayIncludeFifoPromotionsUpToSmallestRoomAndSkipBlockedTickets() {
        offering("boundary", 4, "stu_0102", "stu_0103", "stu_0106", "stu_0105", "stu_0101");
        jdbc.update("UPDATE campus_offering SET add_opens_on=?,add_closes_on=? WHERE course_id='boundary'", today, today);
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='boundary'", today);
        jdbc.update("INSERT INTO campus_room VALUES ('lecture','lecture',4),('exam','exam',2)");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('class','boundary','lecture','CLASS',?,'09:00','10:00'),
                       ('test','boundary','exam','EXAM',?,'11:00','12:00')
                """, today, today);
        jdbc.update("UPDATE campus_waitlist SET blocked_reason='已阻塞' WHERE course_id='boundary' AND student_id='stu_0102'");
        jdbc.update("UPDATE student SET class_id=NULL WHERE student_id='stu_0103'");
        long invalid = ticket("boundary", "stu_0103");
        long tail = ticket("boundary", "stu_0101");
        var job = new WaitlistRecheck(jdbc, enrollment);
        job.run();
        job.run();
        assertThat(roster("boundary")).containsExactly("stu_0105", "stu_0106");
        assertThat(waiting("boundary")).containsExactly("stu_0102", "stu_0103", "stu_0101");
        assertThat(ticket("boundary", "stu_0101")).isEqualTo(tail);
        assertThat(recipients("wait-fail-" + invalid)).containsExactly("stu_0103");
        assertThat(jdbc.queryForObject("SELECT blocked_reason FROM campus_waitlist WHERE ticket=?", String.class, invalid))
                .contains("班级");
        verify(guard, times(1)).lockAdmission("boundary");
    }

    @Test
    void idleScanSkipsClosedFutureImmediateEndedAndBlockedQueuesWithoutLocking() {
        for (String id : List.of("closed", "future", "immediate", "ended", "blocked")) {
            offering(id, 1, "stu_0101");
        }
        jdbc.update("UPDATE campus_offering SET add_closes_on=? WHERE course_id='closed'", today.minusDays(1));
        jdbc.update("UPDATE campus_offering SET add_opens_on=? WHERE course_id='future'", today.plusDays(1));
        jdbc.update("UPDATE campus_offering SET add_opens_on=NULL WHERE course_id='immediate'");
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='ended'", today.minusDays(1));
        jdbc.update("UPDATE campus_waitlist SET blocked_reason='已阻塞' WHERE course_id='blocked'");
        new WaitlistRecheck(jdbc, enrollment).run();
        verify(guard, never()).lockAdmission(anyString());
        verify(guard, never()).lock();
        verify(inbox, never()).notify(anyString(), anyString(), anyString(), anyString(), anyString());
    }

    @Test
    void aWindowThatChangedAfterDiscoveryIsCheckedAgainUnderLock() {
        offering("postponed", 1, "stu_0101");
        jdbc.update("UPDATE campus_offering SET add_opens_on=? WHERE course_id='postponed'", today.plusDays(1));
        enrollment.recheckOpening("postponed");
        assertThat(roster("postponed")).isEmpty();
        assertThat(waiting("postponed")).containsExactly("stu_0101");
    }

    @Test
    void boundedBatchesAdvancePastLongQueuesAndWrapAroundWithoutLosingTickets() {
        var students = jdbc.queryForList("SELECT student_id FROM student ORDER BY student_id LIMIT 33", String.class);
        offering("batch00", 33, students.toArray(String[]::new));
        for (int i = 1; i <= 16; i++) offering("batch%02d".formatted(i), 1, "stu_0101");
        var job = new WaitlistRecheck(jdbc, enrollment);
        job.run();
        assertThat(roster("batch00")).containsExactlyElementsOf(students.subList(0, 32));
        assertThat(waiting("batch00")).containsExactly(students.get(32));
        assertThat(roster("batch16")).isEmpty();
        job.run();
        assertThat(roster("batch16")).containsExactly("stu_0101");
        assertThat(waiting("batch00")).containsExactly(students.get(32));
        job.run();
        assertThat(roster("batch00")).containsExactlyElementsOf(students);
        assertThat(waiting("batch00")).isEmpty();
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void twoNodesObserveTheSameVacancyBeforeEitherLocksAndCommitOnce() throws Exception {
        offering("dual", 1, "stu_0102", "stu_0101");
        long first = ticket("dual", "stu_0102");
        long second = ticket("dual", "stu_0101");
        var ready = new CyclicBarrier(2);
        var sessions = ConcurrentHashMap.<Integer>newKeySet();
        doAnswer(invocation -> {
            assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isTrue();
            sessions.add(jdbc.queryForObject("SELECT SESSION_ID()", Integer.class));
            ready.await(10, TimeUnit.SECONDS);
            return invocation.callRealMethod();
        }).when(guard).lockAdmission("dual");
        var pool = Executors.newFixedThreadPool(2);
        try {
            var a = pool.submit(new WaitlistRecheck(jdbc, enrollment)::run);
            var b = pool.submit(new WaitlistRecheck(jdbc, enrollment)::run);
            a.get(20, TimeUnit.SECONDS);
            b.get(20, TimeUnit.SECONDS);
        } finally {
            pool.shutdownNow();
        }
        assertThat(sessions).hasSize(2);
        assertThat(roster("dual")).containsExactly("stu_0102");
        assertThat(waiting("dual")).containsExactly("stu_0101");
        assertThat(ticket("dual", "stu_0101")).isEqualTo(second);
        assertThat(recipients("wait-ok-" + first)).containsExactly("stu_0102");
        verify(inbox, times(1)).notify(eq("STUDENT"), eq("stu_0102"), anyString(), eq("enroll"), eq("wait-ok-" + first));
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void failedNoticeRollsBackOneCourseAndRetriesWithoutDelayingItsNeighbor() {
        offering("retry-a", 1, "stu_0103");
        offering("retry-b", 1, "stu_0104");
        long first = ticket("retry-a", "stu_0103");
        doThrow(new CannotAcquireLockException("test notice failure")).doCallRealMethod()
                .when(inbox).notify(eq("STUDENT"), eq("stu_0103"), anyString(), eq("enroll"), eq("wait-ok-" + first));
        var job = new WaitlistRecheck(jdbc, enrollment);
        job.run();
        assertThat(roster("retry-a")).isEmpty();
        assertThat(ticket("retry-a", "stu_0103")).isEqualTo(first);
        assertThat(recipients("wait-ok-" + first)).isEmpty();
        assertThat(roster("retry-b")).containsExactly("stu_0104");
        job.run();
        assertThat(roster("retry-a")).containsExactly("stu_0103");
        assertThat(waiting("retry-a")).isEmpty();
        assertThat(recipients("wait-ok-" + first)).containsExactly("stu_0103");
    }
}
