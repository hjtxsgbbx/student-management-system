package com.example.sms.results;

import com.example.sms.ApiTestSupport;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import static org.assertj.core.api.Assertions.assertThat;

@TestPropertySource(properties = "spring.datasource.url=jdbc:h2:mem:results_race;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1")
class ResultsRaceTest extends ApiTestSupport {
    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void concurrentReviewersCanApplyTheChangeOnlyOnce() throws Exception {
        jdbc.update("""
                INSERT INTO campus_admin(admin_id,login_name,name,password)
                SELECT 'admin_race','reviewer02','复核人二',password FROM campus_admin WHERE admin_id='adm_01'
                """);
        String id = ok(postReq("/api/results/changes", teacherToken(), """
                {"sheetId":"sh_03a","studentId":"stu_0101","version":5,"kind":"RETAKE","score":66,"reason":"重修通过"}
                """)).path("id").asText();
        String first = login("admin01"), second = login("reviewer02");
        String path = "/api/results/changes/" + id + "/decision";
        String previewPath = "/api/results/changes/" + id + "/impact";
        var preview = ok(getReq(previewPath, first));
        assertThat(ok(getReq(previewPath, second))).isEqualTo(preview);
        String body = om.writeValueAsString(java.util.Map.of("approve", true, "decision", "复核通过", "preview", preview));
        var pool = Executors.newFixedThreadPool(2);
        var start = new CountDownLatch(1);
        try {
            var a = pool.submit(() -> { start.await(); return decide(path, first, body); });
            var b = pool.submit(() -> { start.await(); return decide(path, second, body); });
            start.countDown();
            assertThat(java.util.List.of(a.get(10, TimeUnit.SECONDS), b.get(10, TimeUnit.SECONDS)))
                    .containsExactlyInAnyOrder(200, 409);
        } finally {
            pool.shutdownNow();
        }
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'", Integer.class))
                .isEqualTo(6);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event WHERE request_id=?", Integer.class, id))
                .isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key=?", Integer.class, "approved:" + id))
                .isEqualTo(1);
    }

    private int decide(String path, String token, String body) throws Exception {
        return postReq(path, token, body)
                .andReturn().getResponse().getStatus();
    }
}
