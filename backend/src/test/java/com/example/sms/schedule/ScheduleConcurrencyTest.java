package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@TestPropertySource(properties = "spring.datasource.url=jdbc:h2:mem:schedule_race;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE")
@DirtiesContext
class ScheduleConcurrencyTest extends ApiTestSupport {
    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void onlyOneOfFourConcurrentApplicantsGetsTheLastPlace() throws Exception {
        jdbc.update("INSERT INTO campus_term VALUES ('race-term','并发选课','2020-01-01','2099-12-31')");
        jdbc.update("INSERT INTO course (course_id,code,name,owner_teacher_id,created_at) VALUES ('race','RACE','并发测试','t_01',CURRENT_TIMESTAMP)");
        jdbc.update("INSERT INTO campus_offering VALUES ('race','race-term','RACE',2,1)");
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
