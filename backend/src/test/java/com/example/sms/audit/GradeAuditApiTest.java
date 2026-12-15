package com.example.sms.audit;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:audit_worker;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"
})
class GradeAuditApiTest extends ApiTestSupport {
    private static final String AUDIT = "/api/teacher/audit";
    private static final String DRAFT = "/api/teacher/courses/crs_01/scoresheets/grp_01a";
    private static final String PUBLISHED = "/api/teacher/courses/crs_03/scoresheets/grp_03a";
    private static final String NOTE = PUBLISHED + "/feedback/stu_0101";
    @Autowired PlatformTransactionManager transactions;

    @Test void generatesRequestIdsForSuccessAndDenialAndIgnoresClientHeader() throws Exception {
        String supplied = "a".repeat(32);
        var denied = mvc.perform(get(AUDIT).header("X-Request-ID", supplied))
                .andExpect(status().isUnauthorized()).andReturn().getResponse();
        var success = mvc.perform(get("/api/teacher/gradebook")
                        .header("Authorization", "Bearer " + teacherToken()).header("X-Request-ID", supplied))
                .andExpect(status().isOk()).andReturn().getResponse();
        assertThat(denied.getHeader("X-Request-ID")).matches("[0-9a-f]{32}").isNotEqualTo(supplied);
        assertThat(success.getHeader("X-Request-ID")).matches("[0-9a-f]{32}")
                .isNotEqualTo(supplied).isNotEqualTo(denied.getHeader("X-Request-ID"));
    }

    @Test void emptyAuditHasStablePageEnvelope() throws Exception {
        JsonNode result = ok(getReq(AUDIT, teacherToken()));
        assertThat(result.get("items")).isEmpty();
        assertThat(result.get("total").asLong()).isZero();
        assertThat(result.get("page").asInt()).isEqualTo(1);
        assertThat(result.get("pageSize").asInt()).isEqualTo(20);
    }

    @Test void scoreEventsPreserveNullZeroSnapshotsVersionsAndRequestCorrelation() throws Exception {
        String token = teacherToken();
        var saved = putReq(DRAFT, token, "{\"version\":6,\"scores\":["
                + "{\"studentId\":\"stu_0101\",\"score\":0},"
                + "{\"studentId\":\"stu_0102\",\"score\":null},"
                + "{\"studentId\":\"stu_0103\",\"score\":59.90}]}")
                .andExpect(status().isOk()).andReturn().getResponse();
        JsonNode body = ok(getReq(AUDIT, token));
        assertThat(body.get("total").asLong()).isEqualTo(2);
        JsonNode first = eventFor(body, "stu_0101");
        JsonNode second = eventFor(body, "stu_0102");
        assertThat(first.get("beforeScore").isNull()).isTrue();
        assertThat(first.get("afterScore").decimalValue()).isEqualByComparingTo("0");
        assertThat(second.get("beforeScore").decimalValue()).isEqualByComparingTo("0");
        assertThat(second.get("afterScore").isNull()).isTrue();
        for (JsonNode item : body.get("items")) {
            assertThat(item.get("eventId").asText()).matches("[0-9a-f]{32}");
            assertThat(item.get("requestId").asText()).isEqualTo(saved.getHeader("X-Request-ID"));
            assertThat(item.get("action").asText()).isEqualTo("SCORE_CHANGED");
            assertThat(item.get("courseId").asText()).isEqualTo("crs_01");
            assertThat(item.get("groupId").asText()).isEqualTo("grp_01a");
            assertThat(item.get("scoresheetId").asText()).isEqualTo("sh_01a");
            assertThat(item.get("actorId").asText()).isEqualTo("t_01");
            assertThat(item.get("actorName").asText()).isEqualTo(jdbc.queryForObject("SELECT name FROM teacher WHERE teacher_id='t_01'", String.class));
            assertThat(item.get("courseCode").asText()).isEqualTo(jdbc.queryForObject("SELECT code FROM course WHERE course_id='crs_01'", String.class));
            assertThat(item.get("courseName").asText()).isEqualTo(jdbc.queryForObject("SELECT name FROM course WHERE course_id='crs_01'", String.class));
            assertThat(item.get("className").asText()).isEqualTo(jdbc.queryForObject("SELECT class_name_snapshot FROM course_group WHERE group_id='grp_01a'", String.class));
            assertThat(item.get("sno").asText()).isNotBlank();
            assertThat(item.get("studentName").asText()).isNotBlank();
            assertThat(item.get("fromVersion").asInt()).isEqualTo(6);
            assertThat(item.get("toVersion").asInt()).isEqualTo(7);
            assertThat(item.get("beforeNote").isNull()).isTrue();
            assertThat(item.get("afterNote").isNull()).isTrue();
            assertThat(OffsetDateTime.parse(item.get("recordedAt").asText())).isNotNull();
        }
        assertThat(body.toString()).doesNotContain(token, "password", "loginName", "ipAddress", "rawBody");
        jdbc.update("UPDATE teacher SET name='renamed teacher' WHERE teacher_id='t_01'");
        jdbc.update("UPDATE student SET name='renamed student',sno='new-sno' WHERE student_id='stu_0101'");
        jdbc.update("UPDATE course SET code='NEW-CODE',name='renamed course' WHERE course_id='crs_01'");
        jdbc.update("UPDATE course_group SET class_name_snapshot='renamed class' WHERE group_id='grp_01a'");
        JsonNode historic = eventFor(ok(getReq(AUDIT, token)), "stu_0101");
        assertThat(historic).isEqualTo(first);
    }

    @Test void emptyBatchesCannotAdvanceVersionOrInvalidateAnotherEditor() throws Exception {
        String token = teacherToken();
        for (String batch : new String[]{"{\"version\":6}", "{\"version\":6,\"scores\":null}",
                "{\"version\":6,\"scores\":[]}"}) {
            JsonNode error = expect(400, putReq(DRAFT, token, batch));
            assertThat(error.get("error").asText()).isEqualTo("INVALID_SCORE");
            assertThat(error.get("partialSave").asBoolean()).isFalse();
        }
        assertThat(ok(getReq(DRAFT, token)).get("version").asInt()).isEqualTo(6);
        // A real batch with unchanged values still succeeds on the original version.
        JsonNode saved = ok(putReq(DRAFT, token, "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0102\",\"score\":0.0},{\"studentId\":\"stu_0101\",\"score\":null}]}"));
        assertThat(saved.get("version").asInt()).isEqualTo(7);
        assertThat(ok(getReq(AUDIT, token)).get("total").asLong()).isZero();
    }

    @Test void duplicateStudentsRejectTheWholeBatchWithoutAuditOrVersionChange() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq(DRAFT, token));
        JsonNode error = expect(400, putReq(DRAFT, token, """
                {"version":6,"scores":[{"studentId":"stu_0101","score":1},
                 {"studentId":"stu_0102","score":84},{"studentId":"stu_0101","score":null}]}
                """));
        assertThat(error.get("error").asText()).isEqualTo("INVALID_SCORE");
        assertThat(error.get("partialSave").asBoolean()).isFalse();
        assertThat(error.at("/fieldErrors/0/studentId").asText()).isEqualTo("stu_0101");
        assertThat(error.at("/fieldErrors/0/reason").asText()).contains("重复");
        assertThat(ok(getReq(DRAFT, token))).isEqualTo(before);
        assertThat(ok(getReq(AUDIT, token)).get("total").asLong()).isZero();
    }

    @Test void staleInvalidAndUnauthorizedSavesDoNotAddAuditEvents() throws Exception {
        String token = teacherToken();
        ok(putReq(DRAFT, token, scores(6, "stu_0101", "70")));
        expect(409, putReq(DRAFT, token, scores(6, "stu_0101", "90")));
        expect(400, putReq(DRAFT, token, "{\"version\":7,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":80},{\"studentId\":\"stu_0102\",\"score\":100.1}]}"));
        expect(400, putReq(DRAFT, token, scores(7, "stu_0201", "70")));
        expect(403, putReq(DRAFT, teacher2Token(), scores(7, "stu_0101", "90")));
        expect(403, putReq(DRAFT, studentToken(), scores(7, "stu_0101", "90")));
        JsonNode result = ok(getReq(AUDIT, token));
        assertThat(result.get("total").asLong()).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT score FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'", java.math.BigDecimal.class)).isEqualByComparingTo("70");
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_01a'", Integer.class)).isEqualTo(7);
    }

    @Test void publishAuditsOnceOnlyAfterWholeSheetConfirmationSucceeds() throws Exception {
        String token = teacherToken();
        expect(409, postReq(DRAFT + "/confirm?version=6", token, "{}"));
        ok(putReq(DRAFT, token, scores(6, "stu_0101", "70")));
        var response = postReq(DRAFT + "/confirm?version=7", token, "{}")
                .andExpect(status().isOk()).andReturn().getResponse();
        expect(409, postReq(DRAFT + "/confirm?version=7", token, "{}"));
        expect(409, putReq(DRAFT, token, scores(8, "stu_0101", "80")));
        JsonNode result = ok(getReq(AUDIT + "?action=SHEET_PUBLISHED", token));
        assertThat(result.get("total").asLong()).isEqualTo(1);
        JsonNode item = result.get("items").get(0);
        assertThat(item.get("fromVersion").asInt()).isEqualTo(7);
        assertThat(item.get("toVersion").asInt()).isEqualTo(8);
        assertThat(item.get("requestId").asText()).isEqualTo(response.getHeader("X-Request-ID"));
        for (String field : List.of("studentId", "sno", "studentName", "beforeScore", "afterScore", "beforeNote", "afterNote")) {
            assertThat(item.get(field).isNull()).as(field).isTrue();
        }
    }

    @Test void feedbackAuditsBeforeAfterAndItsOwnVersionWithoutChangingSheetVersion() throws Exception {
        String token = teacherToken();
        String before = jdbc.queryForObject("SELECT note FROM grade_feedback WHERE scoresheet_id='sh_03a' AND student_id='stu_0101'", String.class);
        ok(putReq(NOTE, token, "{\"version\":1,\"note\":\"  revised note  \"}"));
        ok(putReq(PUBLISHED + "/feedback/stu_0105", token, "{\"version\":0,\"note\":\"first note\"}"));
        expect(409, putReq(NOTE, token, "{\"version\":1,\"note\":\"stale\"}"));
        expect(400, putReq(NOTE, token, "{\"version\":2,\"note\":\" \"}"));
        expect(409, putReq(DRAFT + "/feedback/stu_0101", token, "{\"version\":0,\"note\":\"draft\"}"));
        expect(404, putReq(PUBLISHED + "/feedback/stu_0201", token, "{\"version\":0,\"note\":\"not member\"}"));
        JsonNode result = ok(getReq(AUDIT + "?action=FEEDBACK_CHANGED", token));
        assertThat(result.get("total").asLong()).isEqualTo(2);
        JsonNode revised = eventFor(result, "stu_0101");
        assertThat(revised.get("beforeNote").asText()).isEqualTo(before);
        assertThat(revised.get("afterNote").asText()).isEqualTo("revised note");
        assertThat(revised.get("fromVersion").asInt()).isEqualTo(1);
        assertThat(revised.get("toVersion").asInt()).isEqualTo(2);
        assertThat(revised.get("beforeScore").isNull()).isTrue();
        assertThat(revised.get("afterScore").isNull()).isTrue();
        JsonNode created = eventFor(result, "stu_0105");
        assertThat(created.get("beforeNote").isNull()).isTrue();
        assertThat(created.get("fromVersion").asInt()).isZero();
        assertThat(created.get("toVersion").asInt()).isEqualTo(1);
        assertThat(ok(getReq(PUBLISHED, token)).get("version").asInt()).isEqualTo(5);
    }

    @Test void feedbackNoopKeepsExistingVersionContractWithoutFalseChangeEvent() throws Exception {
        String token = teacherToken();
        String before = jdbc.queryForObject("SELECT note FROM grade_feedback WHERE scoresheet_id='sh_03a' AND student_id='stu_0101'", String.class);
        JsonNode saved = ok(putReq(NOTE, token, om.writeValueAsString(java.util.Map.of("version", 1, "note", before))));
        assertThat(saved.get("version").asInt()).isEqualTo(2);
        assertThat(ok(getReq(AUDIT, token)).get("total").asLong()).isZero();
    }

    @Test void queryAndCountBothEnforceOwnershipAndRejectStudentAndExplicitOtherCourse() throws Exception {
        String token = teacherToken();
        ok(putReq(DRAFT, token, scores(6, "stu_0101", "70")));
        expect(401, getReq(AUDIT, null));
        expect(403, getReq(AUDIT, studentToken()));
        expect(403, getReq(AUDIT + "?courseId=crs_05", token));
        expect(403, getReq(AUDIT + "?courseId=crs_01", teacher2Token()));
        JsonNode other = ok(getReq(AUDIT + "?teacherId=t_01&q=70", teacher2Token()));
        assertThat(other.get("items")).isEmpty();
        assertThat(other.get("total").asLong()).isZero();
        jdbc.update("UPDATE course SET owner_teacher_id='t_02' WHERE course_id='crs_01'");
        assertThat(ok(getReq(AUDIT, token)).get("total").asLong()).isZero();
        assertThat(ok(getReq(AUDIT, teacher2Token())).get("total").asLong()).isEqualTo(1);
    }

    @Test void filtersPaginationBoundsAndTiesAreDeterministic() throws Exception {
        String token = teacherToken();
        ok(putReq(DRAFT, token, "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":70},{\"studentId\":\"stu_0102\",\"score\":10},{\"studentId\":\"stu_0103\",\"score\":60}]}"));
        jdbc.update("UPDATE grade_audit_event SET recorded_at='2026-01-01 00:00:00'");
        List<String> expected = jdbc.queryForList("SELECT event_id FROM grade_audit_event ORDER BY recorded_at DESC,event_id DESC", String.class);
        List<String> actual = new ArrayList<>();
        for (int page = 1; page <= 3; page++) {
            JsonNode result = ok(getReq(AUDIT + "?page=" + page + "&pageSize=1", token));
            assertThat(result.get("total").asLong()).isEqualTo(3);
            actual.add(result.get("items").get(0).get("eventId").asText());
        }
        assertThat(actual).containsExactlyElementsOf(expected);
        JsonNode clamped = ok(getReq(AUDIT + "?page=2147483647&pageSize=1", token));
        assertThat(clamped.get("page").asInt()).isEqualTo(3);
        JsonNode bounded = ok(getReq(AUDIT + "?page=-4&pageSize=2147483647", token));
        assertThat(bounded.get("page").asInt()).isEqualTo(1);
        assertThat(bounded.get("pageSize").asInt()).isEqualTo(100);
        assertThat(ok(getReq(AUDIT + "?page=0&pageSize=0", token)).get("pageSize").asInt()).isEqualTo(20);
        assertThat(ok(getReq(AUDIT + "?courseId=crs_01&action=SCORE_CHANGED&q=2026010101", token)).get("total").asLong()).isEqualTo(1);
        assertThat(ok(getReq(AUDIT + "?courseId=crs_03", token)).get("total").asLong()).isZero();
        assertThat(ok(getReq(AUDIT + "?q=no-such-student", token)).get("items")).isEmpty();
        expect(400, getReq(AUDIT + "?action=DROP_TABLE", token));
    }

    @Test void surroundingTransactionRollbackRemovesBusinessWriteAndAuditTogether() throws Exception {
        TransactionTemplate tx = new TransactionTemplate(transactions);
        tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        tx.executeWithoutResult(state -> {
            try {
                ok(putReq(DRAFT, teacherToken(), scores(6, "stu_0101", "70")));
                assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isEqualTo(1);
                state.setRollbackOnly();
            } catch (Exception ex) { throw new IllegalStateException(ex); }
        });
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_01a'", Integer.class)).isEqualTo(6);
        assertThat(jdbc.queryForObject("SELECT score FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'", java.math.BigDecimal.class)).isNull();
        assertThat(ok(getReq(AUDIT, teacherToken())).get("total").asLong()).isZero();
    }

    private JsonNode eventFor(JsonNode page, String studentId) {
        for (JsonNode item : page.get("items")) if (studentId.equals(item.path("studentId").asText())) return item;
        throw new AssertionError("No audit event for " + studentId);
    }

    private String scores(int version, String student, String score) {
        return "{\"version\":" + version + ",\"scores\":[{\"studentId\":\"" + student + "\",\"score\":" + score + "}]}";
    }
}
