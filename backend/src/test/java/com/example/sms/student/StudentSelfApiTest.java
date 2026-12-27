package com.example.sms.student;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * E6-1 / E6-2：学生侧。
 *
 * <p>核心是 BR15：未公布的课程，服务端<b>连草稿分数都不下发</b>；
 * 以及 BR08：0 分是真实分数，显示 0.0 且计为未通过。
 */
class StudentSelfApiTest extends ApiTestSupport {

    private JsonNode itemByCourse(JsonNode items, String courseId) {
        for (JsonNode item : items) {
            if (courseId.equals(item.get("courseId").asText())) {
                return item;
            }
        }
        return null;
    }

    @Test
    @DisplayName("E6-1 本人身份与当前班级")
    void currentIdentity() throws Exception {
        JsonNode me = ok(getReq("/api/student/me", studentToken()));

        assertThat(me.get("studentId").asText()).isEqualTo("stu_0101");
        assertThat(me.get("sno").asText()).isEqualTo("2026010101");
        assertThat(me.get("name").asText()).isEqualTo("张伟");
        assertThat(me.get("className").asText()).isEqualTo("2026计算机应用1班");
        // 已分班时不出现 classLabel
        assertThat(me.has("classLabel")).isFalse();
    }

    @Test
    @DisplayName("S24 未分班：className 为空且 classLabel 明确为「未分班」，不留空白")
    void unassignedStudent() throws Exception {
        // 种子里所有学生都有班级，这里直接把班级置空，模拟"还没分班"
        jdbc.update("UPDATE student SET class_id = NULL WHERE student_id = 'stu_0101'");

        JsonNode me = ok(getReq("/api/student/me", studentToken()));

        assertThat(me.get("sno").asText()).isEqualTo("2026010101");
        assertThat(me.has("classId") && !me.get("classId").isNull()).isFalse();
        assertThat(me.get("classLabel").asText()).isEqualTo("未分班");
    }

    @Test
    @DisplayName("E6-2 已加入的全部课程都列出来（含未公布），通过线 60")
    void listsAllJoinedCourses() throws Exception {
        JsonNode body = ok(getReq("/api/student/courses", studentToken()));

        assertThat(body.path("studentId").asText()).isEqualTo("stu_0101");
        assertThat(body.get("total").asInt()).isEqualTo(4);
        assertThat(body.get("passLine").asDouble()).isEqualTo(60.0);
        assertThat(body.get("items")).hasSize(4);
        assertThat(itemByCourse(body.get("items"), "crs_03").path("publishedAt").asText()).isNotBlank();
        assertThat(itemByCourse(body.get("items"), "crs_01").has("publishedAt")).isFalse();

        // A second student with no memberships must still receive their own identifier.
        JsonNode empty = ok(getReq("/api/student/courses?studentId=stu_0101", login("s2026010205")));
        assertThat(empty.path("studentId").asText()).isEqualTo("stu_0205");
        assertThat(empty.get("total").asInt()).isZero();
        assertThat(empty.get("items")).isEmpty();
    }

    @Test
    @DisplayName("BR15 未公布：score 与 passStatus 都是 null，且标记草稿值已隐藏（不泄露 BR11）")
    void unpublishedNeverLeaksDraft() throws Exception {
        JsonNode items = ok(getReq("/api/student/courses", studentToken())).get("items");
        JsonNode unpublished = itemByCourse(items, "crs_01");

        assertThat(unpublished.get("publishStatus").asText()).isEqualTo("UNPUBLISHED");
        assertThat(unpublished.get("score").isNull()).isTrue();
        assertThat(unpublished.get("passStatus").isNull()).isTrue();
        assertThat(unpublished.get("statusLabel").asText()).isEqualTo("未公布");
        assertThat(unpublished.get("serverDraftScoreHidden").asBoolean()).isTrue();
    }

    @Test
    @DisplayName("BR08 0 分是真实分数：显示 0 并计为未通过（不是「未录入」）")
    void zeroScoreIsRealScore() throws Exception {
        JsonNode items = ok(getReq("/api/student/courses", studentToken())).get("items");
        JsonNode crs05 = itemByCourse(items, "crs_05");

        assertThat(crs05.get("publishStatus").asText()).isEqualTo("PUBLISHED");
        assertThat(crs05.get("score").asDouble()).isZero();
        assertThat(crs05.get("passStatus").asText()).isEqualTo("FAILED");
        assertThat(crs05.get("statusLabel").asText()).isEqualTo("未通过");
    }

    @Test
    @DisplayName("不及格分（42）计为未通过")
    void failingScore() throws Exception {
        JsonNode items = ok(getReq("/api/student/courses", studentToken())).get("items");
        JsonNode crs03 = itemByCourse(items, "crs_03");

        assertThat(crs03.get("score").asDouble()).isEqualTo(42.0);
        assertThat(crs03.get("passStatus").asText()).isEqualTo("FAILED");
    }

    @Test
    @DisplayName("E6-2 按状态筛选：FAILED 命中 2 门，matchedOf 仍是总门数")
    void filterFailed() throws Exception {
        JsonNode body = ok(getReq("/api/student/courses?status=FAILED", studentToken()));

        assertThat(body.path("studentId").asText()).isEqualTo("stu_0101");
        assertThat(body.get("filter").asText()).isEqualTo("FAILED");
        assertThat(body.get("total").asInt()).isEqualTo(2);
        assertThat(body.get("matchedOf").asInt()).isEqualTo(4);
    }

    @Test
    @DisplayName("E6-2 筛选无匹配：total=0 但 matchedOf=4，与「无课程」区分开")
    void filterNoMatch() throws Exception {
        // 种子数据里张伟没有已通过的课程
        JsonNode body = ok(getReq("/api/student/courses?status=PASSED&studentId=stu_0102", studentToken()));

        // A supplied query string must not override the authenticated student, even for empty results.
        assertThat(body.path("studentId").asText()).isEqualTo("stu_0101");

        assertThat(body.get("total").asInt()).isZero();
        assertThat(body.get("matchedOf").asInt()).isEqualTo(4);
        assertThat(body.get("items")).isEmpty();
    }

    @Test
    @DisplayName("E6-2 筛选未公布：2 门")
    void filterUnpublished() throws Exception {
        JsonNode body = ok(getReq("/api/student/courses?status=UNPUBLISHED", studentToken()));
        assertThat(body.get("total").asInt()).isEqualTo(2);
    }

    @Test
    @DisplayName("X-01 教师调学生接口：403")
    void teacherCannotReadStudentApi() throws Exception {
        expect(403, getReq("/api/student/me", teacherToken()));
        expect(403, getReq("/api/student/courses?studentId=stu_0101", teacherToken()));
    }

    @Test
    @DisplayName("未登录访问学生接口：401")
    void requiresAuth() throws Exception {
        expect(401, getReq("/api/student/courses", null));
    }
}
