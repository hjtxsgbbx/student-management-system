package com.example.sms;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.charset.StandardCharsets;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 接口测试基类。
 *
 * <p>两级隔离：H2 内存库（{@code @ActiveProfiles({"h2", "verification"})}）保证不碰 MySQL；
 * {@code @Transactional} 让每个测试结束时回滚，所以每个用例都从同一份种子数据开始，
 * 用"改完了"的假设写断言也不会互相污染。
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles({"h2", "verification"})
@Transactional
public abstract class ApiTestSupport {

    protected static final String TEACHER = "teacher01";
    protected static final String TEACHER2 = "teacher02";
    protected static final String STUDENT = "s2026010101";

    @Autowired
    protected MockMvc mvc;

    @Autowired
    protected ObjectMapper om;

    /** 少数场景（造"未分班"、造"登录名已被占用"）需要直接动库；@Transactional 会在用例结束回滚。 */
    @Autowired
    protected JdbcTemplate jdbc;

    /* ---------------- token ---------------- */

    protected String teacherToken() throws Exception {
        return login(TEACHER);
    }

    protected String teacher2Token() throws Exception {
        return login(TEACHER2);
    }

    protected String studentToken() throws Exception {
        return login(STUDENT);
    }

    protected String login(String loginName) throws Exception {
        String body = "{\"loginName\":\"" + loginName + "\",\"password\":\"123456\"}";
        String json = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        return om.readTree(json).get("token").asText();
    }

    /* ---------------- 请求 ---------------- */

    protected ResultActions getReq(String path, String token) throws Exception {
        return mvc.perform(auth(get(path), token));
    }

    protected ResultActions postReq(String path, String token, String body) throws Exception {
        return mvc.perform(auth(post(path), token).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    protected ResultActions putReq(String path, String token, String body) throws Exception {
        return mvc.perform(auth(put(path), token).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    protected ResultActions patchReq(String path, String token, String body) throws Exception {
        return mvc.perform(auth(patch(path), token).contentType(MediaType.APPLICATION_JSON).content(body));
    }

    /** Read a fresh student-facing version when intentionally repeating a seat or ticket lifecycle. */
    protected String currentRoster(String course, String token) throws Exception {
        var catalog = ok(getReq("/api/schedule/enroll", token));
        for (var row : catalog.get("courses")) {
            if (course.equals(row.get("courseId").asText())) {
                return course + "?expectedRosterVersion=" + row.get("rosterVersion").asText();
            }
        }
        throw new AssertionError("Missing course " + course);
    }

    protected ResultActions deleteReq(String path, String token) throws Exception {
        return mvc.perform(auth(delete(path), token));
    }

    private MockHttpServletRequestBuilder auth(MockHttpServletRequestBuilder builder, String token) {
        if (token != null) {
            builder.header("Authorization", "Bearer " + token);
        }
        return builder;
    }

    /** 把响应体解析成 JSON（必须按 UTF-8 读，否则中文会乱码） */
    protected JsonNode json(ResultActions actions) throws Exception {
        String body = actions.andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        return body.isEmpty() ? om.createObjectNode() : om.readTree(body);
    }

    /** 期望 200 并返回 JSON */
    protected JsonNode ok(ResultActions actions) throws Exception {
        return json(actions.andExpect(status().isOk()));
    }

    /** 期望指定状态码并返回 JSON（用于断言错误体） */
    protected JsonNode expect(int expectedStatus, ResultActions actions) throws Exception {
        return json(actions.andExpect(status().is(expectedStatus)));
    }
}
