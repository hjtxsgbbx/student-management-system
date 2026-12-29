package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.forwardedUrl;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** E1-1 / E1-2 / E2-1 与 X-01 权限边界（BR01、BR02、BR14）。 */
class AuthApiTest extends ApiTestSupport {

    @Test
    @DisplayName("课堂登录落点可直接刷新，匿名页面只转交静态外壳")
    void classroomEntryForwardsOnlyTheShell() throws Exception {
        for (String path : List.of("/teacher/dashboard", "/student/grades")) {
            mvc.perform(get(path))
                    .andExpect(status().isOk())
                    .andExpect(forwardedUrl("/index.html"));
        }
        mvc.perform(get("/api/me")).andExpect(status().isUnauthorized());
    }

    @Test
    @DisplayName("教师登录：返回 TEACHER 与教师落点；登录名两端空格被忽略")
    void teacherLogin() throws Exception {
        JsonNode node = json(mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"loginName\":\" teacher01 \",\"password\":\"123456\"}"))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk()));

        assertThat(node.get("token").asText()).isNotBlank();
        assertThat(node.get("user").get("role").asText()).isEqualTo("TEACHER");
        assertThat(node.get("user").get("name").asText()).isEqualTo("李明");
        assertThat(node.get("user").get("userId").asText()).isEqualTo("t_01");
        assertThat(node.get("redirectTo").asText()).isEqualTo("/teacher/dashboard");
    }

    @Test
    @DisplayName("学生登录：返回 STUDENT 与学生落点")
    void studentLogin() throws Exception {
        JsonNode login = ok(postReq("/api/auth/login", null,
                "{\"loginName\":\"s2026010101\",\"password\":\"123456\"}"));
        assertThat(login.get("user").get("role").asText()).isEqualTo("STUDENT");
        assertThat(login.get("redirectTo").asText()).isEqualTo("/student/grades");
        JsonNode me = ok(getReq("/api/me", login.get("token").asText()));
        assertThat(me.get("role").asText()).isEqualTo("STUDENT");
        assertThat(me.get("userId")).isEqualTo(login.get("user").get("userId"));
    }

    @Test
    @DisplayName("口令错误：401 BAD_CREDENTIALS（与「登录过期」分开）")
    void badCredentials() throws Exception {
        JsonNode body = expect(401, mvc.perform(post("/api/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"loginName\":\"teacher01\",\"password\":\"wrong\"}")));
        assertThat(body.get("code").asInt()).isEqualTo(401);
        assertThat(body.get("error").asText()).isEqualTo("BAD_CREDENTIALS");
    }

    @Test
    @DisplayName("登录名为空：400 且错误落在 loginName 字段上")
    void blankLoginName() throws Exception {
        JsonNode body = expect(400, mvc.perform(post("/api/auth/login")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"loginName\":\"\",\"password\":\"123456\"}")));
        assertThat(body.get("error").asText()).isEqualTo("VALIDATION_FAILED");
        assertThat(body.get("fieldErrors").get(0).get("field").asText()).isEqualTo("loginName");
    }

    @Test
    @DisplayName("无 token 访问受保护接口：401 UNAUTHORIZED")
    void noToken() throws Exception {
        JsonNode body = expect(401, getReq("/api/me", null));
        assertThat(body.get("error").asText()).isEqualTo("UNAUTHORIZED");
    }

    @Test
    @DisplayName("/api/me 教师：两条导航，顺序固定为 课程 → 目录")
    void teacherNavigation() throws Exception {
        JsonNode me = ok(getReq("/api/me", teacherToken()));
        assertThat(me.get("userId").asText()).isEqualTo("t_01");
        assertThat(me.get("department").asText()).isEqualTo("计算机系");

        JsonNode nav = me.get("navigation");
        assertThat(nav).hasSize(2);
        List<String> keys = new ArrayList<>();
        nav.forEach(n -> keys.add(n.get("key").asText()));
        assertThat(keys).containsExactly("courses", "directory");
        assertThat(nav.get(0).get("to").asText()).isEqualTo("/teacher/courses");
        assertThat(nav.get(1).get("carriesStories")).hasSize(7);
    }

    @Test
    @DisplayName("/api/me 学生：四个主入口，且看不到教师入口（BR02）")
    void studentNavigation() throws Exception {
        JsonNode me = ok(getReq("/api/me", studentToken()));
        JsonNode nav = me.get("navigation");
        assertThat(nav).hasSize(4);
        assertThat(nav.findValuesAsText("key")).containsExactly("today", "courses", "grades", "campus");
        assertThat(nav.findValuesAsText("to")).containsExactly(
                "/student/today", "/student/courses", "/student/grades", "/campus/home");
        assertThat(me.get("department").asText()).isEqualTo("2026计算机应用1班");
    }

    @Test
    @DisplayName("学生调教师接口：403 且响应体不含任何业务数据")
    void studentCannotCallTeacherApi() throws Exception {
        JsonNode body = expect(403, getReq("/api/teacher/courses", studentToken()));
        assertThat(body.get("error").asText()).isEqualTo("FORBIDDEN");
        // 硬约束：只有 code / error / message 三个字段
        assertThat(body.size()).isEqualTo(3);
        assertThat(body.has("items")).isFalse();
    }

    @Test
    @DisplayName("教师调学生接口：403")
    void teacherCannotCallStudentApi() throws Exception {
        expect(403, getReq("/api/student/courses", teacherToken()));
    }

    @Test
    @DisplayName("退出只让当前这个 token 失效（BR14：不声称全局登出）")
    void logoutInvalidatesOnlyThisToken() throws Exception {
        String token = teacherToken();
        String other = teacherToken();
        ok(getReq("/api/me", token));

        ok(postReq("/api/auth/logout", token, "{}"));

        expect(401, getReq("/api/me", token));
        // 另一个会话仍然有效
        ok(getReq("/api/me", other));
    }

    @Test
    @DisplayName("健康检查：根路径能拿到前端页面")
    void servesFrontend() throws Exception {
        int status = mvc.perform(get("/")).andReturn().getResponse().getStatus();
        assertThat(status).isEqualTo(200);
    }

    /* ---------------- E1-3 学生自助注册 ---------------- */

    @Test
    @DisplayName("E1-3 注册成功：给待注册学生补账号，返回 token 并落到学生页")
    void registerSuccess() throws Exception {
        JsonNode node = ok(postReq("/api/auth/register", null,
                "{\"sno\":\"2026010408\",\"name\":\"龚悦\",\"password\":\"abc123456789XYZ\"}"));

        assertThat(node.get("token").asText()).isNotBlank();
        assertThat(node.get("user").get("role").asText()).isEqualTo("STUDENT");
        assertThat(node.get("user").get("loginName").asText()).isEqualTo("s2026010408");
        assertThat(node.get("redirectTo").asText()).isEqualTo("/student/grades");

        // 注册后能直接用自己设的口令登录
        JsonNode login = ok(postReq("/api/auth/login", null,
                "{\"loginName\":\"s2026010408\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(login.get("user").get("name").asText()).isEqualTo("龚悦");
        assertThat(login.get("redirectTo")).isEqualTo(node.get("redirectTo"));
    }

    @Test
    @DisplayName("E1-3 重复注册：409 ALREADY_REGISTERED")
    void registerTwiceIsRejected() throws Exception {
        ok(postReq("/api/auth/register", null,
                "{\"sno\":\"2026010408\",\"name\":\"龚悦\",\"password\":\"abc123456789XYZ\"}"));
        JsonNode again = expect(409, postReq("/api/auth/register", null,
                "{\"sno\":\"2026010408\",\"name\":\"龚悦\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(again.get("error").asText()).isEqualTo("ALREADY_REGISTERED");
    }

    @Test
    @DisplayName("E1-3 已有账号的学生不能重复注册：409")
    void registerExistingStudentIsRejected() throws Exception {
        JsonNode node = expect(409, postReq("/api/auth/register", null,
                "{\"sno\":\"2026010101\",\"name\":\"张伟\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(node.get("error").asText()).isEqualTo("ALREADY_REGISTERED");
    }

    @Test
    @DisplayName("E1-3 学号不在名单：404 NOT_IN_ROSTER（不能凭空造人）")
    void registerUnknownSnoIsRejected() throws Exception {
        JsonNode node = expect(404, postReq("/api/auth/register", null,
                "{\"sno\":\"99999999\",\"name\":\"张三\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(node.get("error").asText()).isEqualTo("NOT_IN_ROSTER");
    }

    @Test
    @DisplayName("E1-3 姓名与学号不匹配：400 且字段级点名 name")
    void registerNameMismatchIsRejected() throws Exception {
        JsonNode node = expect(400, postReq("/api/auth/register", null,
                "{\"sno\":\"2026010407\",\"name\":\"张伟\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(node.get("error").asText()).isEqualTo("VALIDATION_FAILED");
        assertThat(node.get("fieldErrors").get(0).get("field").asText()).isEqualTo("name");
    }

    @Test
    @DisplayName("E1-3 口令过短：400 且字段级点名 password")
    void registerWeakPasswordIsRejected() throws Exception {
        JsonNode node = expect(400, postReq("/api/auth/register", null,
                "{\"sno\":\"2026010408\",\"name\":\"龚悦\",\"password\":\"123\"}"));
        assertThat(node.get("error").asText()).isEqualTo("VALIDATION_FAILED");
        assertThat(node.get("fieldErrors").get(0).get("field").asText()).isEqualTo("password");
    }
}
