package com.example.sms.workspace;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;

/**
 * E5-1 ~ E5-7：课程工作台。
 *
 * <p>盯三件事：BR08（null ≠ 0）、BR10（确认后整班只读）、BR12（并发冲突并列双方的值）。
 */
class WorkspaceApiTest extends ApiTestSupport {

    private static final String BASE = "/api/teacher/courses/crs_01";
    private static final String SHEET = BASE + "/scoresheets/grp_01a";

    private JsonNode memberById(JsonNode members, String studentId) {
        for (JsonNode m : members) {
            if (studentId.equals(m.get("studentId").asText())) {
                return m;
            }
        }
        return null;
    }

    private JsonNode scoreOf(JsonNode sheet, String studentId) {
        for (JsonNode r : sheet.get("scores")) {
            if (studentId.equals(r.get("studentId").asText())) {
                return r;
            }
        }
        return null;
    }

    /* ---------------- 成员区 ---------------- */

    @Test
    @DisplayName("E5-1 成员区：8 名成员 / 2 个分组，分组是「加入时班级」快照")
    void membersGroupedByJoinedClass() throws Exception {
        JsonNode body = ok(getReq(BASE + "/members", teacherToken()));

        assertThat(body.get("memberTotal").asInt()).isEqualTo(8);
        assertThat(body.get("groupCount").asInt()).isEqualTo(2);
        assertThat(body.get("code").asText()).isEqualTo("JAVA2026A");

        JsonNode group = body.get("groups").get(0);
        assertThat(group.get("groupId").asText()).isEqualTo("grp_01a");
        assertThat(group.get("className").asText()).isEqualTo("2026计算机应用1班");
        assertThat(group.get("memberCount").asInt()).isEqualTo(4);
        assertThat(group.get("confirmed").asBoolean()).isFalse();

        JsonNode member = memberById(body.get("members"), "stu_0101");
        assertThat(member.get("joinedClassName").asText()).isEqualTo("2026计算机应用1班");
        assertThat(member.get("hasDraftScore").asBoolean()).isFalse();
    }

    @Test
    @DisplayName("E5-1 他人课程：403 且不返回任何学生")
    void othersCourseForbidden() throws Exception {
        JsonNode body = expect(403, getReq("/api/teacher/courses/crs_05/members", teacherToken()));
        assertThat(body.has("members")).isFalse();
    }

    /* ---------------- 成绩单读取 ---------------- */

    @Test
    @DisplayName("BR08 成绩单里 null（未录入）与 0 分同时存在，且是两种不同的事实")
    void nullIsNotZero() throws Exception {
        JsonNode body = ok(getReq(SHEET, teacherToken()));

        assertThat(body.get("version").asInt()).isEqualTo(6);
        assertThat(body.get("status").asText()).isEqualTo("DRAFT");
        assertThat(body.get("locked").asBoolean()).isFalse();
        assertThat(body.get("total").asInt()).isEqualTo(4);

        assertThat(body.get("scores").get(0).get("score").isNull()).isTrue();   // 张伟：未录入
        assertThat(body.get("scores").get(1).get("score").asDouble()).isZero(); // 李静：0 分
        assertThat(body.get("scores").get(2).get("score").asDouble()).isEqualTo(59.9);
    }

    /* ---------------- 暂存 ---------------- */

    @Test
    void onlyExplicitNullCanClearAnExistingScore() throws Exception {
        String token = teacherToken();
        ok(putReq(SHEET, token, """
                {"version":6,"scores":[{"studentId":"stu_0102","score":87.5}]}
                """));
        JsonNode before = ok(getReq(SHEET, token));
        for (String field : new String[]{"", ",\"score\":\"\"", ",\"score\":\"  \"", ",\"score\":\"null\""}) {
            JsonNode error = expect(400, putReq(SHEET, token, """
                    {"version":7,"scores":[{"studentId":"stu_0101","score":71},{"studentId":"stu_0102"%s}]}
                    """.formatted(field)));
            assertThat(error.get("error").asText()).isEqualTo("INVALID_SCORE");
            assertThat(error.at("/fieldErrors/0/row").asInt()).isEqualTo(2);
            assertThat(error.at("/fieldErrors/0/name").asText()).isEqualTo("李静");
            assertThat(error.path("partialSave").asBoolean(true)).isFalse();
            assertThat(ok(getReq(SHEET, token))).isEqualTo(before);
        }
        ok(putReq(SHEET, token, """
                {"version":7,"scores":[{"studentId":"stu_0102","score":null},{"studentId":"stu_0101","score":0}]}
                """));
        JsonNode after = ok(getReq(SHEET, token));
        assertThat(after.get("version").asInt()).isEqualTo(8);
        assertThat(scoreOf(after, "stu_0102").get("score").isNull()).isTrue();
        assertThat(scoreOf(after, "stu_0101").get("score").decimalValue()).isZero();
    }

    @Test
    void malformedSubmissionCannotPoseAsARequestedClearOrRevealAnotherRoster() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq(SHEET, token));
        String request = """
                {"version":5,"scores":[{"score":"错分","invalidFormat":false,"studentId":"stu_0101"},
                  {"studentId":"stu_0102","score":" ","score":null}]}
                """;
        JsonNode other = expect(403, putReq("/api/teacher/courses/crs_05/scoresheets/grp_05a", token, request));
        assertThat(other.has("fieldErrors")).isFalse();
        JsonNode error = expect(400, putReq(SHEET, token, request));
        assertThat(error.path("error").asText()).isEqualTo("INVALID_SCORE");
        assertThat(error.has("yourValues")).isFalse();
        assertThat(error.path("fieldErrors")).hasSize(2);
        assertThat(error.at("/fieldErrors/0/row").asInt()).isOne();
        assertThat(error.at("/fieldErrors/1/row").asInt()).isEqualTo(2);
        assertThat(ok(getReq(SHEET, token))).isEqualTo(before);
    }

    @Test
    void unsupportedWritesReturnProtocolErrorsAndPreserveTheSheet() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq(SHEET, token));
        var patch = patchReq(SHEET, token, "{}");
        assertThat(expect(405, patch).get("error").asText()).isEqualTo("METHOD_NOT_ALLOWED");
        assertThat(patch.andReturn().getResponse().getHeader("Allow")).contains("PUT");
        var plain = mvc.perform(put(SHEET).header("Authorization", "Bearer " + token)
                .contentType("text/plain").content("{}"));
        assertThat(expect(415, plain).get("error").asText()).isEqualTo("UNSUPPORTED_MEDIA_TYPE");
        assertThat(plain.andReturn().getResponse().getHeader("Accept")).contains("application/json");
        assertThat(ok(getReq(SHEET, token))).isEqualTo(before);
    }

    @Test
    @DisplayName("E5-6 非法分数：400 INVALID_SCORE，点名到人，且不做部分保存")
    void invalidScoreRejected() throws Exception {
        JsonNode body = expect(400, putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0103\",\"score\":100.55}]}"));

        assertThat(body.get("error").asText()).isEqualTo("INVALID_SCORE");
        assertThat(body.get("partialSave").asBoolean()).isFalse();
        JsonNode err = body.get("fieldErrors").get(0);
        assertThat(err.get("studentId").asText()).isEqualTo("stu_0103");
        assertThat(err.get("name").asText()).isEqualTo("王强");
        assertThat(err.get("reason").asText()).contains("一位小数");

        // 未保存：版本号没动
        assertThat(ok(getReq(SHEET, teacherToken())).get("version").asInt()).isEqualTo(6);
    }

    @Test
    @DisplayName("E5-6 负数与超过 100 同样被拒")
    void outOfRangeScoresRejected() throws Exception {
        expect(400, putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0102\",\"score\":-1}]}"));
        expect(400, putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0102\",\"score\":101}]}"));
    }

    @Test
    @DisplayName("E5-6 暂存成功：版本号 +1，返回整门课的统计")
    void saveDraftSucceeds() throws Exception {
        JsonNode body = ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":["
                        + "{\"studentId\":\"stu_0101\",\"score\":78},"
                        + "{\"studentId\":\"stu_0102\",\"score\":0},"
                        + "{\"studentId\":\"stu_0103\",\"score\":59.9},"
                        + "{\"studentId\":\"stu_0104\",\"score\":60}]}"));

        assertThat(body.get("version").asInt()).isEqualTo(7);
        assertThat(body.get("savedDraftCount").asInt()).isEqualTo(4);
        assertThat(body.get("untouchedPagesPreserved").asBoolean()).isTrue();

        // 4 人全录入后：未录入只剩另一班的 1 人，不及格 3 人（0 / 59.9 / 45）
        JsonNode stats = body.get("courseStats");
        assertThat(stats.get("totalStudents").asInt()).isEqualTo(8);
        assertThat(stats.get("notRecorded").asInt()).isEqualTo(1);
        assertThat(stats.get("failed").asInt()).isEqualTo(3);
    }

    @Test
    @DisplayName("E5-6 清空后再暂存＝恢复为未录入（null），不是记 0 分")
    void clearingBecomesNull() throws Exception {
        ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0102\",\"score\":null}]}"));

        JsonNode body = ok(getReq(SHEET, teacherToken()));
        assertThat(body.get("scores").get(1).get("score").isNull()).isTrue();
    }

    @Test
    @DisplayName("BR12 旧版本号暂存：409 STALE_VERSION，并列双方的值，且拒绝写入")
    void staleVersionRejected() throws Exception {
        jdbc.update("UPDATE student SET name = '张伟' WHERE student_id = 'stu_0102'");
        // 先让版本从 6 走到 7
        ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":78}]}"));

        JsonNode body = expect(409, putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":85}]}"));

        assertThat(body.get("error").asText()).isEqualTo("STALE_VERSION");
        assertThat(body.get("yourVersion").asInt()).isEqualTo(6);
        assertThat(body.get("currentVersion").asInt()).isEqualTo(7);
        assertThat(body.get("rejectedWrite").asBoolean()).isTrue();
        assertThat(body.get("yourValues").get(0).get("score").asDouble()).isEqualTo(85.0);
        assertThat(body.get("latestValues")).hasSize(4);
        JsonNode latest = body.get("latestValues");
        JsonNode current = ok(getReq(SHEET, teacherToken()));
        for (JsonNode student : current.get("scores")) {
            JsonNode row = memberById(latest, student.get("studentId").asText());
            assertThat(row).isNotNull();
            assertThat(row.get("sno")).isEqualTo(student.get("sno"));
            assertThat(row.get("name")).isEqualTo(student.get("name"));
            assertThat(row.get("score")).isEqualTo(student.get("score"));
            assertThat(row.has("feedback")).isFalse();
        }
        assertThat(memberById(latest, "stu_0101").get("sno").asText()).isEqualTo("2026010101");
        assertThat(memberById(latest, "stu_0102").get("sno").asText()).isEqualTo("2026010102");

        // A stale request cannot look up another group's student or reveal this sheet to other users.
        String outside = "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0201\",\"score\":77}]}";
        JsonNode foreign = expect(409, putReq(SHEET, teacherToken(), outside));
        assertThat(memberById(foreign.get("latestValues"), "stu_0201")).isNull();
        JsonNode echoed = foreign.get("yourValues").get(0);
        assertThat(echoed.path("name").asText("")).isEmpty();
        assertThat(echoed.path("sno").asText("")).isEmpty();
        for (String token : java.util.List.of(studentToken(), teacher2Token())) {
            JsonNode denied = expect(403, putReq(SHEET, token, outside));
            assertThat(denied.has("latestValues")).isFalse();
            assertThat(denied.has("yourValues")).isFalse();
        }
    }

    @Test
    @DisplayName("BR12 被拒的写入不落库：版本不变，分数保持上一次的值")
    void rejectedWriteDoesNotPersist() throws Exception {
        // 第一次：v6 → v7，张伟记 78
        ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":78}]}"));

        // 第二次：仍用 v6，想把张伟改成 90 → 必须被拒
        JsonNode stale = expect(409, putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":90}]}"));
        assertThat(stale.get("error").asText()).isEqualTo("STALE_VERSION");

        JsonNode sheet = ok(getReq(SHEET, teacherToken()));
        // 版本仍是 v7（没有被二次 +1）
        assertThat(sheet.get("version").asInt()).isEqualTo(7);
        // 分数仍是 78（90 没有偷偷写进去）
        assertThat(scoreOf(sheet, "stu_0101").get("score").asDouble()).isEqualTo(78.0);
    }

    @Test
    @DisplayName("分页上界：pageSize 超过 100 被夹住，page 不会超过总页数（成绩单）")
    void scoresheetPaginationBounds() throws Exception {
        JsonNode body = ok(getReq(SHEET + "?page=99&pageSize=100000", teacherToken()));
        assertThat(body.get("pageSize").asInt()).isEqualTo(100);
        assertThat(body.path("recorded").asInt(-1)).isEqualTo(3);
        assertThat(body.path("firstMissingPage").asInt(-1)).isEqualTo(1);
        JsonNode later = ok(getReq(SHEET + "?page=2&pageSize=2", teacherToken()));
        assertThat(later.path("recorded").asInt(-1)).isEqualTo(3);
        assertThat(later.path("firstMissingPage").asInt(-1)).isEqualTo(1);
        assertThat(body.get("page").asInt()).isEqualTo(1);      // 一共 1 页，夹回第 1 页
        assertThat(body.get("total").asInt()).isEqualTo(4);
        assertThat(body.get("scores")).hasSize(4);
    }

    @Test
    void nullScoreRowNeverWritesOrCrashesEvenOnConflict() throws Exception {
        String token = teacherToken();
        for (int version : java.util.List.of(6, 5)) {
            JsonNode error = expect(400, putReq(SHEET, token,
                    "{\"version\":" + version + ",\"scores\":[{\"studentId\":\"stu_0101\",\"score\":82},null]}"));
            assertThat(error.path("error").asText()).isEqualTo("INVALID_SCORE");
        }
        JsonNode sheet = ok(getReq(SHEET, token));
        assertThat(sheet.path("version").asInt()).isEqualTo(6);
        assertThat(scoreOf(sheet, "stu_0101").path("score").isNull()).isTrue();
    }

    @Test
    void publishingChecksTheRevisionReviewedByTheTeacher() throws Exception {
        String token = teacherToken();
        ok(putReq(SHEET, token, "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":82}]}"));
        JsonNode error = expect(409, postReq(SHEET + "/confirm?version=6", token, "{}"));
        assertThat(error.path("error").asText()).isEqualTo("STALE_VERSION");
        assertThat(ok(getReq(SHEET, token)).path("locked").asBoolean()).isFalse();
        assertThat(ok(postReq(SHEET + "/confirm?version=7", token, "{}")).path("locked").asBoolean()).isTrue();
    }

    @Test void publicationMustRecheckRosterWhenOnlyUnscoredStudentLeaves() throws Exception {
        String teacher = teacherToken();
        var reviewed = ok(getReq(SHEET, teacher));
        assertThat(reviewed.path("classTotal").asInt()).isEqualTo(4);
        ok(deleteReq(BASE + "/members/stu_0101", teacher));
        var stale = expect(409, postReq(SHEET + "/confirm?version=" + reviewed.get("version"), teacher, "{}"));
        assertThat(stale.path("error").asText()).isEqualTo("STALE_VERSION");
        var fresh = ok(getReq(SHEET, teacher));
        assertThat(fresh.path("classTotal").asInt()).isEqualTo(3);
        assertThat(fresh.path("locked").asBoolean()).isFalse();
        assertThat(ok(postReq(SHEET + "/confirm?version=" + fresh.get("version"), teacher, "{}"))
                .path("locked").asBoolean()).isTrue();
    }

    @Test void admissionAndReplacementInvalidatePriorReviewEvenAtTheSameHeadcount() throws Exception {
        String teacher = teacherToken();
        var before = ok(getReq(SHEET, teacher));
        ok(deleteReq(BASE + "/members/stu_0101", teacher));
        var afterRemoval = ok(getReq(SHEET, teacher));
        ok(postReq(BASE + "/members", teacher, "{\"studentId\":\"stu_0105\"}"));
        var after = ok(getReq(SHEET, teacher));
        assertThat(after.get("classTotal")).isEqualTo(before.get("classTotal"));
        assertThat(after.get("version").asInt()).isGreaterThan(afterRemoval.get("version").asInt());
        for (var old : java.util.List.of(before, afterRemoval)) {
            var error = expect(409, postReq(SHEET + "/confirm?version=" + old.get("version"), teacher, "{}"));
            assertThat(error.path("error").asText()).isEqualTo("STALE_VERSION");
        }
    }

    @Test void unversionedPublicationCannotExposeANewerRevision() throws Exception {
        String token = teacherToken();
        ok(putReq(SHEET, token, "{\"version\":6,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":85}]}"));
        ok(putReq(SHEET, token, "{\"version\":7,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":91}]}"));
        expect(400, postReq(SHEET + "/confirm", token, "{}"));
        expect(409, postReq(SHEET + "/confirm?version=7", token, "{}"));
        assertThat(ok(getReq(SHEET, token)).path("locked").asBoolean()).isFalse();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_01a'",Integer.class)).isZero();
        assertThat(ok(postReq(SHEET + "/confirm?version=8", token, "{}")).path("locked").asBoolean()).isTrue();
    }

    @Test void classFiltersUseTheWholeRosterAndPreserveWholeClassTotals() throws Exception {
        String token = teacherToken();
        var rows = ok(getReq(SHEET + "?filter=failed&pageSize=1&page=2",token));
        assertThat(rows.path("total").asInt()).isEqualTo(2);
        assertThat(rows.path("classTotal").asInt()).isEqualTo(4);
        assertThat(rows.path("classRecorded").asInt()).isEqualTo(3);
        assertThat(rows.path("scores").get(0).path("score").asDouble()).isEqualTo(59.9);
        assertThat(ok(getReq(SHEET+"?filter=missing&q=0101",token)).path("total").asInt()).isOne();
        assertThat(ok(getReq(SHEET+"?filter=missing&q=0102",token)).path("total").asInt()).isZero();
        assertThat(ok(getReq(SHEET+"?filter=from60",token)).path("total").asInt()).isOne();
        expect(400,getReq(SHEET+"?filter=unsupported",token));
    }

    /* ---------------- 确认 ---------------- */

    @Test
    @DisplayName("E5-7 有未录入时确认被拒：409 INCOMPLETE_SHEET，列出相关学生")
    void confirmWithMissingScoresRejected() throws Exception {
        JsonNode body = expect(409, postReq(BASE + "/scoresheets/grp_01b/confirm?version=3", teacherToken(), "{}"));

        assertThat(body.get("error").asText()).isEqualTo("INCOMPLETE_SHEET");
        assertThat(body.get("notRecorded")).hasSize(1);
        assertThat(body.get("notRecorded").get(0).get("name").asText()).isEqualTo("孙悦");
        assertThat(body.get("scannedPages").get(0).asInt()).isEqualTo(1);
    }

    @Test
    @DisplayName("BR10 确认成功后整班永久只读：再暂存一律 409 SHEET_LOCKED 且不写入")
    void confirmLocksSheet() throws Exception {
        // 先把 4 人填满再确认
        ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":["
                        + "{\"studentId\":\"stu_0101\",\"score\":78},"
                        + "{\"studentId\":\"stu_0102\",\"score\":0},"
                        + "{\"studentId\":\"stu_0103\",\"score\":59.9},"
                        + "{\"studentId\":\"stu_0104\",\"score\":60}]}"));

        JsonNode confirmed = ok(postReq(SHEET + "/confirm?version=7", teacherToken(), "{}"));
        assertThat(confirmed.get("status").asText()).isEqualTo("CONFIRMED");
        assertThat(confirmed.get("locked").asBoolean()).isTrue();
        assertThat(confirmed.get("studentVisible").asBoolean()).isTrue();
        // 同课程其他班不受影响
        assertThat(confirmed.get("otherGroupsAffected").asBoolean()).isFalse();

        JsonNode locked = expect(409, putReq(SHEET, teacherToken(),
                "{\"version\":7,\"scores\":[{\"studentId\":\"stu_0101\",\"score\":90}]}"));
        assertThat(locked.get("error").asText()).isEqualTo("SHEET_LOCKED");
        assertThat(locked.get("noWrite").asBoolean()).isTrue();

        // 确认后读出来是只读态
        JsonNode sheet = ok(getReq(SHEET, teacherToken()));
        assertThat(sheet.get("locked").asBoolean()).isTrue();
        assertThat(sheet.get("status").asText()).isEqualTo("CONFIRMED");
        assertThat(sheet.get("confirmedBy").asText()).isEqualTo("t_01");
    }

    @Test
    @DisplayName("BR10 重复确认：第二次 409 SHEET_LOCKED，且 confirmed_by 不被覆盖")
    void confirmTwiceIsRejected() throws Exception {
        ok(putReq(SHEET, teacherToken(),
                "{\"version\":6,\"scores\":["
                        + "{\"studentId\":\"stu_0101\",\"score\":78},"
                        + "{\"studentId\":\"stu_0102\",\"score\":11},"
                        + "{\"studentId\":\"stu_0103\",\"score\":59.9},"
                        + "{\"studentId\":\"stu_0104\",\"score\":60}]}"));

        JsonNode first = ok(postReq(SHEET + "/confirm?version=7", teacherToken(), "{}"));
        assertThat(first.get("status").asText()).isEqualTo("CONFIRMED");

        // 再点一次：条件更新影响 0 行 → 409，而不是把确认人和时间又改一遍
        JsonNode second = expect(409, postReq(SHEET + "/confirm?version=7", teacherToken(), "{}"));
        assertThat(second.get("error").asText()).isEqualTo("SHEET_LOCKED");

        JsonNode sheet = ok(getReq(SHEET, teacherToken()));
        assertThat(sheet.get("confirmedBy").asText()).isEqualTo("t_01");
        assertThat(sheet.get("locked").asBoolean()).isTrue();
    }

    /* ---------------- 批量 / 单人加入 ---------------- */

    @Test
    @DisplayName("E5-2 批量加入预览：该班 10 人，已在课程 4 人，将加入 6 人")
    void bulkPreview() throws Exception {
        JsonNode body = ok(postReq(BASE + "/members:bulk", teacherToken(),
                "{\"dryRun\":true,\"classId\":\"cls_02\"}"));

        assertThat(body.get("className").asText()).isEqualTo("2026计算机应用2班");
        assertThat(body.get("classStudentCount").asInt()).isEqualTo(10);
        assertThat(body.get("alreadyMember").asInt()).isEqualTo(4);
        assertThat(body.get("toAdd").asInt()).isEqualTo(6);
        assertThat(body.get("sample").get(0).get("action").asText()).isIn("ADD", "SKIP_ALREADY_MEMBER");
    }

    @Test
    @DisplayName("E5-2 批量加入执行：新增 6 跳过 4，且不自动同步后续新增学生")
    void bulkExecute() throws Exception {
        String teacher = teacherToken();
        String path = BASE + "/members:bulk";
        var review = ok(postReq(path, teacher, "{\"dryRun\":true,\"classId\":\"cls_02\"}"));
        JsonNode body = ok(postReq(path, teacher,
                "{\"dryRun\":false,\"classId\":\"cls_02\",\"preview\":" + review.get("preview") + "}"));

        assertThat(body.get("added").asInt()).isEqualTo(6);
        assertThat(body.get("skipped").asInt()).isEqualTo(4);
        assertThat(body.get("memberTotalAfter").asInt()).isEqualTo(14);
        assertThat(body.get("autoSyncNewStudents").asBoolean()).isFalse();
        var updated = ok(getReq(BASE + "/scoresheets/grp_01b", teacher));
        assertThat(updated.get("version").asInt()).isEqualTo(4);
        assertThat(ok(getReq(SHEET, teacher)).get("version").asInt()).isEqualTo(6);
    }

    @Test
    @DisplayName("E5-3 单人加入已在课程的学生：409 ALREADY_MEMBER，并给出加入时与当前班级")
    void addExistingMember() throws Exception {
        JsonNode body = expect(409, postReq(BASE + "/members", teacherToken(),
                "{\"studentId\":\"stu_0102\"}"));

        assertThat(body.get("error").asText()).isEqualTo("ALREADY_MEMBER");
        JsonNode existing = body.get("existing");
        assertThat(existing.get("joinedClassName").asText()).isEqualTo("2026计算机应用1班");
        assertThat(existing.get("currentClassName").asText()).isEqualTo("2026计算机应用1班");
        assertThat(existing.get("score").asDouble()).isZero();
    }

    @Test
    @DisplayName("E5-3 成员成绩为 null 时重复加入也必须正常返回 409（回归：曾因 Optional.of(null) 抛 NPE）")
    void addExistingMemberWithNullScore() throws Exception {
        // 张伟在 crs_01 里分数为未录入（null）
        JsonNode body = expect(409, postReq(BASE + "/members", teacherToken(),
                "{\"studentId\":\"stu_0101\"}"));

        assertThat(body.get("error").asText()).isEqualTo("ALREADY_MEMBER");
        assertThat(body.get("existing").get("studentId").asText()).isEqualTo("stu_0101");
        assertThat(body.get("existing").get("score").isNull()).isTrue();
    }

    /* ---------------- 移除 ---------------- */

    @Test
    @DisplayName("E5-4 移除有草稿成绩的成员：409 HAS_DRAFT_SCORE（先清空并暂存）")
    void removeMemberWithDraftScore() throws Exception {
        JsonNode body = expect(409, deleteReq(BASE + "/members/stu_0202", teacherToken()));

        assertThat(body.get("error").asText()).isEqualTo("HAS_DRAFT_SCORE");
        assertThat(body.get("existingScore").asDouble()).isEqualTo(75.5);
    }

    @Test
    @DisplayName("E5-4 移除已锁定成绩单里的成员：409 SHEET_LOCKED（crs_03 已确认）")
    void removeMemberFromLockedSheet() throws Exception {
        JsonNode body = expect(409,
                deleteReq("/api/teacher/courses/crs_03/members/stu_0101", teacherToken()));

        assertThat(body.get("error").asText()).isEqualTo("SHEET_LOCKED");
        assertThat(body.get("scoresheet").asText()).isEqualTo("sh_03a");
    }

    @Test
    @DisplayName("E5-4 无草稿成绩的成员可以移除")
    void removeMemberWithoutScore() throws Exception {
        // 张伟在 grp_01a 里没有草稿成绩
        JsonNode body = ok(deleteReq(BASE + "/members/stu_0101", teacherToken()));
        assertThat(body.get("removed").asBoolean()).isTrue();
        assertThat(body.get("memberTotalAfter").asInt()).isEqualTo(7);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'",
                Integer.class)).isZero();
    }

    /* ---------------- 越权 ---------------- */

    @Test
    @DisplayName("X-01 他人课程的成绩单：403 且不返回任何分数")
    void othersSheetForbidden() throws Exception {
        JsonNode body = expect(403,
                getReq("/api/teacher/courses/crs_05/scoresheets/grp_05a", teacherToken()));
        assertThat(body.has("scores")).isFalse();
    }
}
