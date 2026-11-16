package com.example.sms.course;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

/** E3-1 / E3-2 / E3-3：我的课程（BR02 只列本人、BR06 有成员不可删、BR13 统计口径）。 */
class CourseApiTest extends ApiTestSupport {

    private JsonNode courseById(JsonNode items, String courseId) {
        for (JsonNode item : items) {
            if (courseId.equals(item.get("courseId").asText())) {
                return item;
            }
        }
        return null;
    }

    @Test
    @DisplayName("E3-1 只列本人课程：4 门，且不含他人课程 crs_05")
    void listsOnlyOwnCourses() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses", teacherToken())).get("items");
        assertThat(items).hasSize(4);
        assertThat(courseById(items, "crs_05")).isNull();
    }

    @Test
    @DisplayName("BR13 统计口径：crs_01 为 8 名成员 / 未录入 2 / 不及格 3（0 与 59.9 计不及格）")
    void statsFollowBr13() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses", teacherToken())).get("items");
        JsonNode stats = courseById(items, "crs_01").get("stats");
        assertThat(stats.get("totalStudents").asInt()).isEqualTo(8);
        assertThat(stats.get("notRecorded").asInt()).isEqualTo(2);
        assertThat(stats.get("failed").asInt()).isEqualTo(3);
    }

    @Test
    @DisplayName("零值统计照常显示 0，不留空（crs_04 无成员）")
    void zeroStatsAreRealZeros() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses", teacherToken())).get("items");
        JsonNode stats = courseById(items, "crs_04").get("stats");
        assertThat(stats.get("totalStudents").asInt()).isZero();
        assertThat(stats.get("notRecorded").asInt()).isZero();
        assertThat(stats.get("failed").asInt()).isZero();
    }

    @Test
    @DisplayName("时间对外带时区偏移（$conventions.timeType）")
    void createdAtHasOffset() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses", teacherToken())).get("items");
        assertThat(courseById(items, "crs_01").get("createdAt").asText()).endsWith("+08:00");
    }

    @Test
    @DisplayName("E3-2 新建课程：201，归属自动记为当前教师，三项统计全 0")
    void createCourse() throws Exception {
        JsonNode created = expect(201, postReq("/api/teacher/courses", teacherToken(),
                "{\"code\":\"NET-401\",\"name\":\"计算机网络基础\"}"));

        assertThat(created.get("courseId").asText()).isNotBlank();
        assertThat(created.get("code").asText()).isEqualTo("NET-401");
        assertThat(created.get("ownerTeacherId").asText()).isEqualTo("t_01");
        assertThat(created.get("ownerName").asText()).isEqualTo("李明");
        assertThat(created.get("stats").get("totalStudents").asInt()).isZero();
    }

    @Test
    @DisplayName("E3-2 课程代码重复：400 且错误落在 code 字段上，弹窗不新增")
    void duplicateCodeRejected() throws Exception {
        JsonNode body = expect(400, postReq("/api/teacher/courses", teacherToken(),
                "{\"code\":\"JAVA2026A\",\"name\":\"重复代码\"}"));

        assertThat(body.get("error").asText()).isEqualTo("VALIDATION_FAILED");
        assertThat(body.get("fieldErrors").get(0).get("field").asText()).isEqualTo("code");
        assertThat(body.get("fieldErrors").get(0).get("reason").asText()).contains("已被使用");
    }

    @Test
    @DisplayName("E3-2 课程名称去空格后为空：400 且落在 name 字段")
    void blankNameRejected() throws Exception {
        JsonNode body = expect(400, postReq("/api/teacher/courses", teacherToken(),
                "{\"code\":\"NET-999\",\"name\":\"   \"}"));
        assertThat(body.get("fieldErrors").get(0).get("field").asText()).isEqualTo("name");
    }

    @Test
    @DisplayName("E3-2 课程代码格式非法：400 且落在 code 字段")
    void invalidCodeFormatRejected() throws Exception {
        JsonNode body = expect(400, postReq("/api/teacher/courses", teacherToken(),
                "{\"code\":\"net 401\",\"name\":\"格式非法\"}"));
        assertThat(body.get("fieldErrors").get(0).get("field").asText()).isEqualTo("code");
    }

    @Test
    @DisplayName("E3-3 有成员时删除被拒：409 HAS_MEMBERS，且说明关联人数（未录成绩也不构成理由）")
    void deleteWithMembersRejected() throws Exception {
        JsonNode body = expect(409, deleteReq("/api/teacher/courses/crs_01", teacherToken()));

        assertThat(body.get("error").asText()).isEqualTo("HAS_MEMBERS");
        JsonNode relation = body.get("relation");
        assertThat(relation.get("memberCount").asInt()).isEqualTo(8);
        assertThat(relation.get("code").asText()).isEqualTo("JAVA2026A");
        assertThat(relation.has("membersWithDraftScore")).isTrue();
        assertThat(relation.has("scoreRecordCount")).isTrue();
    }

    @Test
    @DisplayName("E3-3 成员数为 0 时可以删除")
    void deleteEmptyCourse() throws Exception {
        JsonNode created = expect(201, postReq("/api/teacher/courses", teacherToken(),
                "{\"code\":\"TMP-100\",\"name\":\"临时课程\"}"));
        String id = created.get("courseId").asText();

        JsonNode body = ok(deleteReq("/api/teacher/courses/" + id, teacherToken()));
        assertThat(body.get("deleted").asBoolean()).isTrue();
        assertThat(body.get("courseId").asText()).isEqualTo(id);
    }

    @Test
    @DisplayName("X-01 删除他人课程：403，且响应体不含该课程任何数据")
    void cannotDeleteOthersCourse() throws Exception {
        JsonNode body = expect(403, deleteReq("/api/teacher/courses/crs_05", teacherToken()));
        assertThat(body.get("error").asText()).isEqualTo("FORBIDDEN");
        assertThat(body.has("courseId")).isFalse();
    }

    @Test
    @DisplayName("E3-1 搜索按代码过滤")
    void searchByCode() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses?q=WEB", teacherToken())).get("items");
        assertThat(items).hasSize(1);
        assertThat(items.get(0).get("code").asText()).isEqualTo("WEB-101");
    }

    @Test
    @DisplayName("E3-1 搜索无命中返回空数组，与「没有课程」同形（由页面区分）")
    void searchNoMatch() throws Exception {
        JsonNode items = ok(getReq("/api/teacher/courses?q=ZZZ", teacherToken())).get("items");
        assertThat(items).isEmpty();
    }

    @Test
    @DisplayName("未登录访问课程列表：401")
    void requiresAuth() throws Exception {
        expect(401, getReq("/api/teacher/courses", null));
    }
}
