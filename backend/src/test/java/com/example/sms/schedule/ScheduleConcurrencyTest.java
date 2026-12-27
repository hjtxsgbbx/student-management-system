package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.awaitility.Awaitility.await;

import com.example.sms.ApiTestSupport;
import com.example.sms.auth.AuthInterceptor;
import com.example.sms.common.ApiException;
import com.example.sms.common.RequestIdFilter;
import jakarta.servlet.FilterChain;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:schedule_race;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE",
        "app.enrollment.waitlist-interval-millis=250"
})
@DirtiesContext
class ScheduleConcurrencyTest extends ApiTestSupport {
    @Autowired private AcademicRequests requests;
    @Autowired private AuthInterceptor auth;
    @Autowired private RequestIdFilter correlation;

    // Keep the real authentication and audit context, with no controller or test transaction.
    private void asUser(String token, Executable work) throws Throwable {
        var req = new MockHttpServletRequest();
        var res = new MockHttpServletResponse();
        req.addHeader("Authorization", "Bearer " + token);
        assertThat(auth.preHandle(req, res, requests)).isTrue();
        try {
            work.execute();
        } finally {
            auth.afterCompletion(req, res, requests, null);
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void notificationFailureRollsBackApplicationAndApprovalOutsideController() throws Throwable {
        String teacher = teacherToken(), admin = login("admin01");
        jdbc.update("INSERT INTO campus_term VALUES ('txn-term','审批回退','2020-01-01','2099-12-31')");
        jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES ('txn','TXN','审批回退','t_01',CURRENT_TIMESTAMP)");
        jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('txn','txn-term','TXN',2,10)");
        ok(putReq("/api/academic/policies", admin, """
                {"termId":"txn-term","requireApproval":true,"version":0}
                """));
        var application = om.readValue("""
                {"kind":"EXTRA","courseId":"txn","expectedCode":"TXN","expectedRevision":0,
                 "slot":{"courseId":"txn","roomId":"rm_a","date":"2097-08-05","start":"09:00","end":"10:00"},
                 "weeklyStarts":[540,601],"reason":"实验课分周补齐"}
                """, AcademicRequests.Application.class);
        // The last insert fails in the isolated H2 database, after domain writes have run.
        jdbc.execute("ALTER TABLE campus_notice ADD CONSTRAINT refuse_new_notice CHECK (tab_name <> 'requests')");
        try {
            asUser(teacher, () -> assertThatThrownBy(() -> requests.apply(application))
                    .isInstanceOf(DataIntegrityViolationException.class));
            assertThat(jdbc.queryForList("SELECT request_id FROM academic_request WHERE course_id='txn'")).isEmpty();
        } finally {
            jdbc.execute("ALTER TABLE campus_notice DROP CONSTRAINT refuse_new_notice");
        }
        String id = ok(postReq("/api/academic/requests", teacher, om.writeValueAsString(application))).get("id").asText();
        var decision = new AcademicRequests.Decision("APPROVE", 1, "核对两周课次");
        asUser(admin, () -> {
            FilterChain call = (req, res) -> requests.decide(id, decision);
            jdbc.execute("ALTER TABLE campus_notice ADD CONSTRAINT refuse_decision CHECK (event_key NOT LIKE 'decision-%')");
            try {
                assertThatThrownBy(() -> correlation.doFilter(new MockHttpServletRequest(), new MockHttpServletResponse(), call))
                        .isInstanceOf(DataIntegrityViolationException.class);
            } finally {
                jdbc.execute("ALTER TABLE campus_notice DROP CONSTRAINT refuse_decision");
            }
            checkApproval(id, "OFFICE", 1, 0);
            correlation.doFilter(new MockHttpServletRequest(), new MockHttpServletResponse(), call);
            assertThatThrownBy(() -> correlation.doFilter(new MockHttpServletRequest(), new MockHttpServletResponse(), call))
                    .isInstanceOf(ApiException.class);
            checkApproval(id, "APPROVED", 2, 1);
        });
    }

    private void checkApproval(String id, String status, int version, int approvals) {
        assertThat(jdbc.queryForObject("SELECT status FROM academic_request WHERE request_id=?", String.class, id)).isEqualTo(status);
        assertThat(jdbc.queryForObject("SELECT version FROM academic_request WHERE request_id=?", Integer.class, id)).isEqualTo(version);
        assertThat(jdbc.queryForList("SELECT session_id FROM campus_session WHERE course_id='txn'")).hasSize(2 * approvals);
        assertThat(jdbc.queryForList("SELECT event_id FROM schedule_log_ref WHERE ref_kind='A' AND ref_id=?", id)).hasSize(approvals);
        assertThat(jdbc.queryForList("SELECT notice_id FROM campus_notice WHERE event_key=?", "decision-"+id+"-1")).hasSize(approvals);
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void scheduledTaskFillsAnOpenSeatWithoutAnApiRequest() {
        jdbc.update("INSERT INTO campus_term VALUES ('auto-term','自动递补','2020-01-01','2099-12-31')");
        jdbc.update("""
                INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                VALUES ('auto','AUTO','自动递补','t_01',CURRENT_TIMESTAMP)
                """);
        jdbc.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity,add_opens_on)
                VALUES ('auto','auto-term','AUTO',2,1,?)
                """, LocalDate.now().minusDays(1));
        jdbc.update("""
                INSERT INTO campus_waitlist(course_id,student_id,queued_at)
                VALUES ('auto','stu_0102',CURRENT_TIMESTAMP),('auto','stu_0101',CURRENT_TIMESTAMP)
                """);
        await().atMost(10, TimeUnit.SECONDS).untilAsserted(() ->
                assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id='auto'", String.class))
                        .containsExactly("stu_0102"));
        assertThat(jdbc.queryForList("SELECT student_id FROM campus_waitlist WHERE course_id='auto'", String.class))
                .containsExactly("stu_0101");
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void simultaneousParallelApplicationsLeaveOneSeatAndNoTicket() throws Exception {
        jdbc.update("INSERT INTO campus_term VALUES ('dual-term','平行班并发','2020-01-01','2099-12-31')");
        jdbc.update("""
                INSERT INTO course (course_id,code,name,owner_teacher_id,created_at)
                VALUES ('dual-a','DUAL-A','共同科目','t_01',CURRENT_TIMESTAMP),
                       ('dual-b','DUAL-B','共同科目','t_02',CURRENT_TIMESTAMP)
                """);
        jdbc.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity)
                VALUES ('dual-a','dual-term','DUAL',2,1),('dual-b','dual-term','DUAL',2,1)
                """);
        String token = studentToken();
        var start = new CountDownLatch(1);
        var jobs = new ArrayList<Future<Integer>>();
        var pool = Executors.newFixedThreadPool(2);
        try {
            for (String course : List.of("dual-a", "dual-b")) {
                jobs.add(pool.submit(() -> {
                    start.await();
                    return postReq("/api/schedule/enroll/" + course, token, "{}").andReturn().getResponse().getStatus();
                }));
            }
            start.countDown();
            List<Integer> results = new ArrayList<>();
            for (var job : jobs) results.add(job.get(15, TimeUnit.SECONDS));
            assertThat(results).containsExactlyInAnyOrder(200, 409);
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id IN ('dual-a','dual-b')",
                    Integer.class)).isOne();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id IN ('dual-a','dual-b')",
                    Integer.class)).isZero();
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void onlyOneOfFourConcurrentApplicantsGetsTheLastPlace() throws Exception {
        jdbc.update("INSERT INTO campus_term VALUES ('race-term','并发选课','2020-01-01','2099-12-31')");
        jdbc.update("INSERT INTO course (course_id,code,name,owner_teacher_id,created_at) VALUES ('race','RACE','并发测试','t_01',CURRENT_TIMESTAMP)");
        jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES ('race','race-term','RACE',2,1)");
        var tokens = List.of(studentToken(), login("s2026010102"), login("s2026010103"), login("s2026010104"));
        var start = new CountDownLatch(1);
        var jobs = new ArrayList<Future<String>>();
        var pool = Executors.newFixedThreadPool(tokens.size());
        try {
            for (String token : tokens) {
                jobs.add(pool.submit(() -> {
                    start.await();
                    return ok(postReq("/api/schedule/enroll/race", token, "{}")).get("status").asText();
                }));
            }
            start.countDown();
            List<String> results = new ArrayList<>();
            for (var job : jobs) results.add(job.get(15, TimeUnit.SECONDS));
            assertThat(results).containsExactlyInAnyOrder("ENROLLED","WAITING","WAITING","WAITING");
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id='race'",Integer.class))
                    .isOne();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='race'",Integer.class))
                    .isEqualTo(3);
        } finally {
            pool.shutdownNow();
        }
    }
}
