package com.example.sms;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;

import static org.assertj.core.api.Assertions.assertThat;

/** Uses only the shipped H2 profile, deliberately without the verification profile. */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:empty_runtime_policy;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"
})
@ActiveProfiles("h2")
class H2RuntimeIsolationTest {
    @Autowired JdbcTemplate jdbc;
    @Autowired Environment environment;

    @Test void normalH2CreatesTablesWithoutAccountsOrTeachingData() {
        for (String table : List.of("teacher", "student", "school_class", "course", "course_group",
                "course_member", "scoresheet", "score", "grade_feedback", "auth_session", "grade_audit_event")) {
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM " + table, Integer.class))
                    .as("runtime H2 table %s must start empty", table).isZero();
        }
        assertThat(environment.getProperty("app.auth.demo-mode", Boolean.class)).isFalse();
        assertThat(environment.getProperty("app.auth.self-registration-enabled", Boolean.class)).isFalse();
        assertThat(environment.getActiveProfiles()).containsExactly("h2");
        assertThat(getClass().getResource("/db/h2/data.sql")).isNull();
    }
}
