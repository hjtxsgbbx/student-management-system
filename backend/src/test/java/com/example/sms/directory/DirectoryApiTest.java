package com.example.sms.directory;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import static org.assertj.core.api.Assertions.assertThat;

/** E4-1 ~ E4-7：班级与学生目录（共享目录、BR04 原子性与一次性凭据、BR06 删除闸）。 */
class DirectoryApiTest extends ApiTestSupport {

    @Test
    @DisplayName("S03 学号前缀和姓名按原文匹配，分页、总数与回显一致")
    void literalDirectorySearch() throws Exception {
        String teacher = teacherToken();
        String cls = expect(201, postReq("/api/classes", teacher, "{\"name\":\"查询班\"}")).get("classId").asText();
        for (String[] row : new String[][]{{"A_01", "张甲"}, {"AB01", "王!乙"}, {"AC02", "李%丙"},
                                          {"A_03", "乔_安"}, {"Z\\01", "吴!%_丁"}}) {
            var body = om.createObjectNode().put("classId", cls).put("sno", row[0]).put("name", row[1]);
            expect(201, postReq("/api/student-accounts", teacher, body.toString()));
        }
        String token = teacher2Token();
        for (String[] sample : new String[][]{{"A_", "2", "A_03"}, {"A%01", "0", ""}, {"_安", "1", "A_03"},
                                              {"王!", "1", "AB01"}, {"李%", "1", "AC02"}, {"Z\\", "1", "Z\\01"},
                                              {"!%_", "1", "Z\\01"}, {"AC", "1", "AC02"}}) {
            var request = org.springframework.test.web.servlet.request.MockMvcRequestBuilders
                    .get("/api/classes/" + cls + "/students").param("q", sample[0])
                    .param("page", "5").param("pageSize", "1").header("Authorization", "Bearer " + token);
            JsonNode data = ok(mvc.perform(request));
            int count = Integer.parseInt(sample[1]);
            assertThat(data.path("query").asText()).isEqualTo(sample[0]);
            assertThat(data.path("matchedOf").asInt()).isEqualTo(5);
            assertThat(data.path("total").asInt()).as(sample[0]).isEqualTo(count);
            assertThat(data.path("page").asInt()).isEqualTo(Math.max(1, count));
            assertThat(data.path("items")).hasSize(Math.min(1, count));
            assertThat(data.at("/items/0/sno").asText()).isEqualTo(sample[2]);
        }
    }

    private JsonNode classById(JsonNode items, String classId) {
        for (JsonNode item : items) {
            if (classId.equals(item.get("classId").asText())) {
                return item;
            }
        }
        return null;
    }

    /* ---------------- 班级 ---------------- */

    @Test
    @DisplayName("E4-1 共享目录：4 个班级，带学生数")
    void listsSharedClasses() throws Exception {
        JsonNode items = ok(getReq("/api/classes", teacherToken())).get("items");
        assertThat(items).hasSize(4);
        assertThat(classById(items, "cls_01").get("studentCount").asInt()).isEqualTo(6);
        assertThat(classById(items, "cls_02").get("studentCount").asInt()).isEqualTo(10);
    }

    @Test
    @DisplayName("E4-1 共享目录对另一位教师同样可见（不是「我的班级」）")
    void sharedAcrossTeachers() throws Exception {
        JsonNode items = ok(getReq("/api/classes", teacher2Token())).get("items");
        assertThat(items).hasSize(4);
    }

    @Test
    @DisplayName("E4-2 新建班级：201")
    void createClass() throws Exception {
        JsonNode created = expect(201, postReq("/api/classes", teacherToken(),
                "{\"name\":\"2026计算机应用3班\"}"));
        assertThat(created.get("classId").asText()).isNotBlank();
        assertThat(created.get("name").asText()).isEqualTo("2026计算机应用3班");
        assertThat(created.get("studentCount").asInt()).isZero();
    }

    @Test
    @DisplayName("E4-2/E4-3 重名均返回 409 NAME_TAKEN，不新增、不覆盖")
    void duplicateClassName() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq("/api/classes", token));
        String request = "{\"name\":\"　2026计算机应用1班  \"}";
        assertNameConflict(expect(409, postReq("/api/classes", token, request)), "该班级名称已存在");
        assertNameConflict(expect(409, patchReq("/api/classes/cls_02", token, request)), "该班级名称已存在");
        assertThat(ok(getReq("/api/classes", token))).isEqualTo(before);
    }

    @Test
    @DisplayName("S04 空串和纯空白班名均返回 409 NAME_TAKEN，不新增、不覆盖")
    void blankClassName() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq("/api/classes", token));
        for (String name : new String[]{"", "  ", "\t　\n", "\u00a0\ufeff", "\u200b", "\u2060\u200c", "\u3164"}) {
            String request = om.createObjectNode().put("name", name).toString();
            assertNameConflict(expect(409, postReq("/api/classes", token, request)), "班级名称不能为空");
            assertNameConflict(expect(409, patchReq("/api/classes/cls_02", token, request)), "班级名称不能为空");
        }
        assertThat(ok(getReq("/api/classes", token))).isEqualTo(before);
    }

    private static void assertNameConflict(JsonNode body, String reason) {
        assertThat(body.path("error").asText()).isEqualTo("NAME_TAKEN");
        assertThat(body.path("message").asText()).isEqualTo(reason);
        JsonNode fields = body.path("fieldErrors");
        assertThat(fields).hasSize(1);
        assertThat(fields.get(0).path("field").asText()).isEqualTo("name");
        assertThat(fields.get(0).path("reason").asText()).isEqualTo(reason);
    }

    @Test
    @DisplayName("E4-2/E4-3 缺少 name 或值为 null 仍是字段格式错误")
    void missingClassName() throws Exception {
        String token = teacherToken();
        JsonNode before = ok(getReq("/api/classes", token));
        for (String request : new String[]{"{}", "{\"name\":null}"}) {
            JsonNode created = expect(400, postReq("/api/classes", token, request));
            JsonNode renamed = expect(400, patchReq("/api/classes/cls_02", token, request));
            for (JsonNode body : new JsonNode[]{created, renamed}) {
                assertThat(body.path("error").asText()).isEqualTo("VALIDATION_FAILED");
                assertThat(body.at("/fieldErrors/0/field").asText()).isEqualTo("name");
            }
        }
        expect(400, postReq("/api/classes", token, ""));
        expect(400, patchReq("/api/classes/cls_02", token, "null"));
        assertThat(ok(getReq("/api/classes", token))).isEqualTo(before);
    }

    @Test
    @DisplayName("E4-2/E4-3 首尾空白与浏览器一致，保留班名内部空格")
    void trimClassName() throws Exception {
        String token = teacherToken();
        JsonNode created = expect(201, postReq("/api/classes", token, "{\"name\":\"　实验 一班\u00a0\"}"));
        String id = created.path("classId").asText();
        assertThat(created.path("name").asText()).isEqualTo("实验 一班");
        JsonNode renamed = ok(patchReq("/api/classes/" + id, token, "{\"name\":\"\ufeff实验 二班　 \"}"));
        assertThat(renamed.path("name").asText()).isEqualTo("实验 二班");
        assertThat(classById(ok(getReq("/api/classes", token)).path("items"), id).path("name").asText())
                .isEqualTo("实验 二班");
    }

    @Test
    @DisplayName("E4-3 重命名：只改名称，classId 不变")
    void renameClass() throws Exception {
        JsonNode body = ok(patchReq("/api/classes/cls_02", teacherToken(),
                "{\"name\":\"2026计算机应用2班（新）\"}"));
        assertThat(body.get("classId").asText()).isEqualTo("cls_02");
        assertThat(body.get("name").asText()).isEqualTo("2026计算机应用2班（新）");
    }

    @ParameterizedTest
    @ValueSource(strings = {"一班", "🎓"})
    @DisplayName("E4-2 新建班级：去除首尾空白后接受 100 个 UTF-16 单元，拒绝 101 个且不新增")
    void createClassNameLength(String suffix) throws Exception {
        String token = teacherToken();
        String name = "新".repeat(98) + suffix;
        JsonNode created = expect(201, postReq("/api/classes", token, paddedClassName(name)));
        JsonNode before = ok(getReq("/api/classes", token));
        assertThat(classById(before.path("items"), created.path("classId").asText()).path("name").asText())
                .isEqualTo(name);

        assertClassNameTooLong(expect(400, postReq("/api/classes", token, paddedClassName(name + "甲"))));
        assertThat(ok(getReq("/api/classes", token))).isEqualTo(before);
    }

    @ParameterizedTest
    @ValueSource(strings = {"一班", "🎓"})
    @DisplayName("E4-3 改名：去除首尾空白后接受 100 个 UTF-16 单元，拒绝 101 个且不覆盖")
    void renameClassNameLength(String suffix) throws Exception {
        String token = teacherToken();
        String name = "改".repeat(98) + suffix;
        String path = "/api/classes/cls_02";
        ok(patchReq(path, token, paddedClassName(name)));
        JsonNode before = ok(getReq("/api/classes", token));
        assertThat(classById(before.path("items"), "cls_02").path("name").asText()).isEqualTo(name);

        assertClassNameTooLong(expect(400, patchReq(path, token, paddedClassName("乙".repeat(98) + suffix + "甲"))));
        assertThat(ok(getReq("/api/classes", token))).isEqualTo(before);
    }

    private String paddedClassName(String name) {
        return om.createObjectNode().put("name", "\ufeff　" + name + "\u00a0 ").toString();
    }

    private static void assertClassNameTooLong(JsonNode body) {
        String reason = "班级名称过长，最多 100 个长度单位（常用汉字占 1，表情通常占 2）";
        assertThat(body.path("error").asText()).isEqualTo("VALIDATION_FAILED");
        assertThat(body.path("message").asText()).isEqualTo(reason);
        assertThat(body.path("fieldErrors")).hasSize(1);
        assertThat(body.at("/fieldErrors/0/field").asText()).isEqualTo("name");
        assertThat(body.at("/fieldErrors/0/reason").asText()).isEqualTo(reason);
    }

    @Test
    @DisplayName("E4-3 目标班级已消失：404 NOT_FOUND（与名称冲突分开）")
    void renameMissingClass() throws Exception {
        JsonNode body = expect(404, patchReq("/api/classes/cls_99", teacherToken(),
                "{\"name\":\"随便\"}"));
        assertThat(body.get("error").asText()).isEqualTo("NOT_FOUND");
        JsonNode tooLong = expect(404, patchReq("/api/classes/cls_99", teacherToken(),
                paddedClassName("班".repeat(101))));
        assertThat(tooLong.path("error").asText()).isEqualTo("NOT_FOUND");
    }

    @Test
    @DisplayName("E4-4 删除有学生的班级：409 CLASS_IN_USE，并给出关联关系")
    void deleteClassInUse() throws Exception {
        JsonNode body = expect(409, deleteReq("/api/classes/cls_01", teacherToken()));

        assertThat(body.get("error").asText()).isEqualTo("CLASS_IN_USE");
        JsonNode relation = body.get("relation");
        assertThat(relation.get("studentCount").asInt()).isEqualTo(6);
        // cls_01 被 grp_01a / grp_02a / grp_03a / grp_05a 四个分组引用
        assertThat(relation.get("historyCourseGroupRefs").asInt()).isEqualTo(4);
        assertThat(relation.get("hasScoreSheet").asBoolean()).isTrue();
    }

    @Test
    @DisplayName("E4-4 新建的空班级可以删除")
    void deleteEmptyClass() throws Exception {
        JsonNode created = expect(201, postReq("/api/classes", teacherToken(),
                "{\"name\":\"2026临时班\"}"));
        String id = created.get("classId").asText();

        JsonNode body = ok(deleteReq("/api/classes/" + id, teacherToken()));
        assertThat(body.get("deleted").asBoolean()).isTrue();
    }

    @Test
    @DisplayName("分页上界：pageSize 夹到 100，page 夹到总页数（该班学生）")
    void studentPaginationBounds() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_01/students?page=99&pageSize=100000", teacherToken()));
        assertThat(body.get("pageSize").asInt()).isEqualTo(100);
        assertThat(body.get("page").asInt()).isEqualTo(1);      // 6 人 / 100 = 1 页
        assertThat(body.get("total").asInt()).isEqualTo(6);
        assertThat(body.get("items")).hasSize(6);
    }

    /* ---------------- 学生 ---------------- */

    @Test
    @DisplayName("E4-5 该班学生：默认 pageSize=5，共 6 人")
    void listClassStudents() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_01/students", teacherToken()));
        assertThat(body.get("className").asText()).isEqualTo("2026计算机应用1班");
        assertThat(body.get("total").asInt()).isEqualTo(6);
        assertThat(body.get("pageSize").asInt()).isEqualTo(5);
        assertThat(body.get("items")).hasSize(5);
        // 列表里不含口令
        assertThat(body.get("items").get(0).has("password")).isFalse();
    }

    @Test
    @DisplayName("E4-5 搜索无匹配：回显搜索词 + matchedOf，页面据此区别于「该班为空」")
    void searchNoMatch() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_01/students?q=2026019999", teacherToken()));
        assertThat(body.get("total").asInt()).isZero();
        assertThat(body.get("query").asText()).isEqualTo("2026019999");
        assertThat(body.get("matchedOf").asInt()).isEqualTo(6);
        assertThat(body.get("items")).isEmpty();
    }

    @Test
    @DisplayName("E4-5 学号前缀搜索命中")
    void searchBySnoPrefix() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_01/students?q=2026010101", teacherToken()));
        assertThat(body.get("total").asInt()).isEqualTo(1);
        assertThat(body.get("items").get(0).get("sno").asText()).isEqualTo("2026010101");
        assertThat(body.get("matchedOf").asInt()).isEqualTo(6);
    }

    @Test
    @DisplayName("E4-5 姓名片段搜索命中")
    void searchByNameFragment() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_01/students?q=张", teacherToken()));
        assertThat(body.get("total").asInt()).isEqualTo(1);
        assertThat(body.get("items").get(0).get("name").asText()).isEqualTo("张伟");
    }

    @Test
    @DisplayName("E4-6 预览账号：200 且不落库")
    void previewAccount() throws Exception {
        JsonNode body = expect(200, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"孙悦\",\"sno\":\"2026010107\",\"classId\":\"cls_01\",\"dryRun\":true}"));

        assertThat(body.get("preview").get("loginName").asText()).isEqualTo("s2026010107");
        // 预览时不给真实口令
        assertThat(body.get("preview").get("initialPassword").asText()).isNotEqualTo("123456");

        // 未落库：该班仍是 6 人
        JsonNode students = ok(getReq("/api/classes/cls_01/students", teacherToken()));
        assertThat(students.get("total").asInt()).isEqualTo(6);
    }

    @Test
    @DisplayName("S08 账号基础名被占用时自动加后缀（s2026010199 -> s2026010199-2）")
    void loginNameGetsSuffixWhenBaseTaken() throws Exception {
        // 造一个"别的学号、但登录名已是 s2026010199"的记录，让基础名被占用
        jdbc.update("INSERT INTO student (student_id, sno, name, class_id, login_name, password, created_at) "
                + "VALUES ('stu_occupy', '2026019901', '占位学生', 'cls_01', 's2026010199', '123456', CURRENT_TIMESTAMP)");

        JsonNode body = expect(201, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"后缀测试\",\"sno\":\"2026010199\",\"classId\":\"cls_01\"}"));

        assertThat(body.get("account").get("loginName").asText()).isEqualTo("s2026010199-2");
        // 档案仍然建在该学号上，不受后缀影响
        assertThat(body.get("className").asText()).isEqualTo("2026计算机应用1班");
    }

    @Test
    @DisplayName("E4-6 创建学生：201，账号与档案一起建；凭据只出现一次")
    void createStudentAccount() throws Exception {
        JsonNode body = expect(201, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"孙悦\",\"sno\":\"2026010107\",\"classId\":\"cls_01\"}"));

        assertThat(body.get("studentId").asText()).isEqualTo("stu_0107");
        assertThat(body.get("className").asText()).isEqualTo("2026计算机应用1班");

        JsonNode account = body.get("account");
        assertThat(account.get("loginName").asText()).isEqualTo("s2026010107");
        assertThat(account.get("initialPassword").asText()).isEqualTo("123456");
        assertThat(account.get("showOnce").asBoolean()).isTrue();

        // 之后的学生列表里不再出现任何凭据字段（BR04）
        JsonNode students = ok(getReq("/api/classes/cls_01/students", teacherToken()));
        assertThat(students.get("total").asInt()).isEqualTo(7);
        students.get("items").forEach(item -> assertThat(item.has("initialPassword")).isFalse());
    }

    @Test
    @DisplayName("E4-6 学号冲突：409 SNO_TAKEN，点名与谁冲突，且不留半成品（BR04）")
    void snoConflict() throws Exception {
        JsonNode body = expect(409, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"张三\",\"sno\":\"2026010101\",\"classId\":\"cls_01\"}"));

        assertThat(body.get("error").asText()).isEqualTo("SNO_TAKEN");
        assertThat(body.get("conflictWith").get("name").asText()).isEqualTo("张伟");
        assertThat(body.get("atomicity").get("accountCreated").asBoolean()).isFalse();
        assertThat(body.get("atomicity").get("profileCreated").asBoolean()).isFalse();
    }

    @Test
    @DisplayName("E4-6 姓名为空：400 且落在 name 字段")
    void createStudentBlankName() throws Exception {
        JsonNode body = expect(400, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"\",\"sno\":\"2026010107\",\"classId\":\"cls_01\"}"));
        assertThat(body.get("fieldErrors").get(0).get("field").asText()).isEqualTo("name");
    }

    @Test
    void previewAndCreationShareTheDirectoryLimitsAndNeverWriteOnFailure() throws Exception {
        String token = teacherToken();
        String path = "/api/student-accounts";
        String digits = "2".repeat(32);
        int before = jdbc.queryForObject("SELECT COUNT(*) FROM student", Integer.class);
        for (boolean preview : new boolean[]{true,false}) {
            for (String[] invalid : new String[][]{
                    {"name","陈".repeat(65)}, {"sno", digits+"3"}, {"classId","x".repeat(33)},
                    {"name","\u200b"}, {"name","　\u00a0\ufeff"}, {"sno","\u2060"},
                    {"name","𠮷".repeat(32)+"末"}, {"sno","𠮷".repeat(16)+"9"}}) {
                String body = om.createObjectNode().put("name","同学").put("sno",digits)
                        .put("classId","cls_01").put("dryRun",preview).put(invalid[0],invalid[1]).toString();
                JsonNode error = expect(400, postReq(path, token, body));
                assertThat(error.at("/fieldErrors/0/field").asText()).isEqualTo(invalid[0]);
                assertThat(error.has("preview")).isFalse();
                assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM student", Integer.class)).isEqualTo(before);
            }
        }
        for (String[] boundary : new String[][]{
                {"张".repeat(63), "3".repeat(31)}, {"𠮷".repeat(32), digits},
                {"陈".repeat(64), "4".repeat(32)}, {"乔\u200d安 e\u0301", "000012345"}}) {
            String name = boundary[0], sno = boundary[1];
            var valid = om.createObjectNode().put("name", "　" + name + "\u00a0")
                    .put("sno", sno).put("classId", "cls_01");
            JsonNode preview = ok(postReq(path, token, valid.put("dryRun", true).toString()));
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM student", Integer.class)).isEqualTo(before);
            JsonNode created = expect(201, postReq(path, token, valid.put("dryRun", false).toString()));
            String account = created.at("/account/loginName").asText();
            assertThat(account).isEqualTo(preview.at("/preview/loginName").asText());
            JsonNode student = ok(getReq("/api/me", login(account)));
            assertThat(student.get("userId")).isEqualTo(created.get("studentId"));
            assertThat(student.path("role").asText()).isEqualTo("STUDENT");
            assertThat(jdbc.queryForObject("SELECT name FROM student WHERE sno=?", String.class, sno)).isEqualTo(name);
            before++;
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM student", Integer.class)).isEqualTo(before);
        }
    }

    @Test
    @DisplayName("E4-7 删除已加入课程的学生：409 STUDENT_IN_COURSE，列出关联课程")
    void deleteStudentInCourse() throws Exception {
        JsonNode body = expect(409, deleteReq("/api/students/stu_0101", teacherToken()));

        assertThat(body.get("error").asText()).isEqualTo("STUDENT_IN_COURSE");
        JsonNode relation = body.get("relation");
        assertThat(relation.get("sno").asText()).isEqualTo("2026010101");
        assertThat(relation.get("joinedCourses")).hasSize(4);
        // 张伟有两条已填成绩：crs_03 的 42 与 crs_05 的 0（0 也是真实成绩）
        assertThat(relation.get("scoreRecordCount").asInt()).isEqualTo(2);
    }

    @Test
    @DisplayName("E4-7 无课程关联的学生可以删除")
    void deleteStudentWithoutCourse() throws Exception {
        expect(201, postReq("/api/student-accounts", teacherToken(),
                "{\"name\":\"临时生\",\"sno\":\"2026019999\",\"classId\":\"cls_01\"}"));
        JsonNode created = ok(getReq("/api/classes/cls_01/students?q=2026019999", teacherToken()));
        String studentId = created.get("items").get(0).get("studentId").asText();

        JsonNode body = ok(deleteReq("/api/students/" + studentId, teacherToken()));
        assertThat(body.get("deleted").asBoolean()).isTrue();
    }

    @Test
    @DisplayName("X-01 学生访问共享目录：403")
    void studentCannotAccessDirectory() throws Exception {
        expect(403, getReq("/api/classes", studentToken()));
    }

    @Test
    @DisplayName("E4-5 学生列表带 registered 标记：待注册学生为 false")
    void studentListCarriesRegisteredFlag() throws Exception {
        JsonNode body = ok(getReq("/api/classes/cls_04/students?pageSize=20", teacherToken()));
        boolean sawPending = false;
        boolean sawRegistered = false;
        for (JsonNode it : body.get("items")) {
            String sno = it.get("sno").asText();
            if ("2026010408".equals(sno)) {            // 龚悦：种子里的"待注册"
                assertThat(it.get("registered").asBoolean()).isFalse();
                sawPending = true;
            }
            if ("2026010407".equals(sno)) {            // 岳鹏：已有账号
                assertThat(it.get("registered").asBoolean()).isTrue();
                sawRegistered = true;
            }
        }
        assertThat(sawPending).as("应能出现在待注册学生").isTrue();
        assertThat(sawRegistered).as("应能看到已注册学生").isTrue();
    }
}
