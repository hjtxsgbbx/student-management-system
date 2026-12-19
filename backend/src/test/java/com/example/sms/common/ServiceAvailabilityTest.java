package com.example.sms.common;

import java.sql.SQLException;
import java.sql.SQLTransientConnectionException;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.CannotGetJdbcConnectionException;

import static org.assertj.core.api.Assertions.assertThat;

class ServiceAvailabilityTest {
    private final GlobalExceptionHandler errors = new GlobalExceptionHandler();

    @Test
    void lostDatabaseConnectionsWarnAgainstBlindResubmission() {
        for (Exception failure : new Exception[] {
                new CannotGetJdbcConnectionException("connection details"),
                new RuntimeException(new SQLException("connection details", "08S01")),
                new SQLTransientConnectionException("connection details")}) {
            var response = errors.handleOther(failure);
            assertThat(response.getStatusCode().value()).isEqualTo(503);
            assertThat(response.getBody()).containsEntry("code", 503)
                    .containsEntry("error", "SERVICE_UNAVAILABLE");
            assertThat(response.getBody().get("message").toString())
                    .contains("核对结果").doesNotContain("connection details");
        }
    }

    @Test
    void unrelatedDatabaseErrorsDoNotAdvertiseTemporaryUnavailability() {
        var failure = new SQLException("constraint details", "23000");
        var response = errors.handleOther(failure);
        assertThat(response.getStatusCode().value()).isEqualTo(500);
        assertThat(response.getBody()).containsEntry("error", "INTERNAL_ERROR");
        assertThat(response.getBody().toString()).doesNotContain("constraint details");
    }
}
