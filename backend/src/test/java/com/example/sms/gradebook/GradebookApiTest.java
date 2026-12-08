package com.example.sms.gradebook;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.nio.charset.StandardCharsets;
import java.util.stream.StreamSupport;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class GradebookApiTest extends ApiTestSupport {
    private static final String BOARD = "/api/teacher/gradebook";
    private static final String SHEET = "/api/teacher/courses/crs_03/scoresheets/grp_03a";
    private static final String DRAFT = "/api/teacher/courses/crs_01/scoresheets/grp_01a";
    private static final String NOTE = SHEET + "/feedback/stu_0101";
    private static final String COURSES = "/api/student/courses";

    private JsonNode row(JsonNode rows, String key, String id) {
        return StreamSupport.stream(rows.spliterator(), false)
                .filter(r -> id.equals(r.path(key).asText())).findFirst().orElseThrow();
    }

    @Test void distributionIncludesZeroButNotMissingAndKeepsEmptyCourse() throws Exception {
        JsonNode rows = ok(getReq(BOARD, teacherToken())).get("groups");
        assertThat(rows.size()).isEqualTo(5);
        JsonNode a = row(rows, "groupId", "grp_01a");
        assertThat(a.get("members").asInt()).isEqualTo(4);
        assertThat(a.get("recorded").asInt()).isEqualTo(3);
        assertThat(a.get("points").asDouble()).isEqualTo(119.9);
        assertThat(a.get("below60").asInt()).isEqualTo(2);
        assertThat(a.get("from60").asInt()).isEqualTo(1);
        JsonNode empty = row(rows, "courseId", "crs_04");
        assertThat(empty.get("groupId").isNull()).isTrue();
        assertThat(empty.get("members").asInt()).isZero();
        assertThat(rows.toString()).doesNotContain("crs_05", "stu_0101");
    }

    @Test void bandsPartitionAtBoundaries() throws Exception {
        jdbc.update("UPDATE score SET score=CASE student_id WHEN 'stu_0101' THEN 69.9 WHEN 'stu_0102' THEN 70 WHEN 'stu_0103' THEN 85 ELSE 100 END WHERE scoresheet_id='sh_01a'");
        JsonNode a = row(ok(getReq(BOARD, teacherToken())).get("groups"), "groupId", "grp_01a");
        assertThat(a.get("below60").asInt()).isZero();
        assertThat(a.get("from60").asInt()).isEqualTo(1);
        assertThat(a.get("from70").asInt()).isEqualTo(1);
        assertThat(a.get("from85").asInt()).isEqualTo(2);
    }

    @Test void boardRequiresTeacherAndScopesAtQuery() throws Exception {
        expect(401, getReq(BOARD, null));
        expect(403, getReq(BOARD, studentToken()));
        JsonNode b = ok(getReq(BOARD + "?teacherId=t_01", teacher2Token())).get("groups");
        assertThat(b.size()).isEqualTo(1);
        assertThat(b.get(0).get("courseId").asText()).isEqualTo("crs_05");
    }

    @Test void confirmedExportIsFullQuotedUtf8AndScoped() throws Exception {
        jdbc.update("UPDATE student SET name=? WHERE student_id='stu_0106'", "  =test,\"学员\"");
        var response = getReq(SHEET + "/export", teacherToken()).andExpect(status().isOk()).andReturn().getResponse();
        String csv = response.getContentAsString(StandardCharsets.UTF_8);
        assertThat(response.getHeader("Content-Disposition")).contains("attachment");
        assertThat(response.getHeader("Cache-Control")).contains("no-store");
        assertThat(csv).startsWith("\uFEFF").contains("2026010101", "42.0", "\"'  =test,\"\"学员\"\"\"").doesNotContain("2026010201");
        assertThat(csv.lines().count()).isEqualTo(4);
        expect(409, getReq(DRAFT + "/export", teacherToken()));
        expect(403, getReq(SHEET + "/export", teacher2Token()));
        expect(403, getReq(SHEET + "/export", studentToken()));
    }

    @Test void feedbackKeepsScoresLockedAndIsVisibleOnlyToRecipient() throws Exception {
        String t = teacherToken();
        String path = SHEET + "/feedback/stu_0105";
        String text = "请继续整理课堂笔记";
        ok(putReq(path, t, "{\"version\":0,\"note\":\"" + text + "\"}"));
        JsonNode student = row(ok(getReq(COURSES, login("s2026010105"))).get("items"), "courseId", "crs_03");
        assertThat(student.get("feedback").asText()).isEqualTo(text);
        assertThat(student.get("score").asDouble()).isEqualTo(90.5);
        assertThat(ok(getReq(COURSES, studentToken())).toString()).doesNotContain(text);
        JsonNode entry = row(ok(getReq(SHEET, t)).get("scores"), "studentId", "stu_0105");
        assertThat(entry.get("feedbackVersion").asInt()).isEqualTo(1);
        expect(409, putReq(path, t, "{\"version\":0,\"note\":\"旧窗口\"}"));
        ok(putReq(path, t, "{\"version\":1,\"note\":\"修订建议\"}"));
        assertThat(ok(getReq(SHEET, t)).get("version").asInt()).isEqualTo(5);
    }

    @Test void feedbackRejectsDraftWrongOwnerNonMemberAndInvalidText() throws Exception {
        String payload = "{\"version\":0,\"note\":\"建议\"}";
        String t = teacherToken();
        expect(409, putReq(DRAFT + "/feedback/stu_0101", t, payload));
        expect(403, putReq(NOTE, studentToken(), payload));
        expect(403, putReq(NOTE, teacher2Token(), payload));
        expect(404, putReq(SHEET + "/feedback/stu_0201", t, payload));
        expect(400, putReq(NOTE, t, payload.replace("建议", "  ")));
        expect(400, putReq(NOTE, t, payload.replace("建议", "文".repeat(241))));
    }
}
