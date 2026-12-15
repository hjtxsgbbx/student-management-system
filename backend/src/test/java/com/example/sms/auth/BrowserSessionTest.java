package com.example.sms.auth;

import com.example.sms.ApiTestSupport;
import com.example.sms.auth.dto.LoginResponse;
import com.example.sms.auth.dto.UserSummary;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class BrowserSessionTest extends ApiTestSupport {
    private static final String LOGIN = "/api/auth/login";
    private static final String LOGOUT = "/api/auth/logout";
    private static final String INPUT = "{\"loginName\":\"teacher01\",\"password\":\"123456\"}";
    private static final String CLIENT = "X-SMS-Client";
    private static final String CSRF = "X-CSRF-Token";

    @Test void productionForcesSecureCookieEvenBehindTlsTerminatingProxy() {
        var environment = new MockEnvironment();
        environment.setActiveProfiles("prod");
        var response = new MockHttpServletResponse();
        var result = new BrowserSession(environment).login(
                new LoginResponse("private", new UserSummary("1", "user", "姓名", "TEACHER"), "/teacher/dashboard"),
                true, new MockHttpServletRequest(), response);
        assertThat(response.getHeader("Set-Cookie")).contains("__Host-sms-session=private", "HttpOnly", "Secure",
                "SameSite=Strict", "Path=/").doesNotContain("Domain=");
        assertThat(result.toString()).doesNotContain("private");
    }

    @Test void cookieIsOpaqueAndCsrfProofIsBoundToOneSession() throws Exception {
        var login = mvc.perform(post(LOGIN).contentType(MediaType.APPLICATION_JSON).content(INPUT)
                .header(CLIENT, "browser").header("Sec-Fetch-Site", "same-origin")).andExpect(status().isOk());
        var response = login.andReturn().getResponse();
        Cookie cookie = response.getCookie("sms-session");
        assertThat(cookie).isNotNull();
        assertThat(response.getHeader("Set-Cookie")).contains("HttpOnly", "SameSite=Strict", "Path=/api");
        assertThat(response.getHeader("Cache-Control")).isEqualTo("no-store");
        assertThat(json(login).has("token")).isFalse();
        assertThat(json(login).toString()).doesNotContain(cookie.getValue());

        var identity = mvc.perform(get("/api/me").cookie(cookie).header(CLIENT, "browser")).andExpect(status().isOk());
        var proof = identity.andReturn().getResponse().getHeader(CSRF);
        assertThat(proof).matches("[a-f0-9]{64}").isNotEqualTo(TokenStore.digest(cookie.getValue()));
        assertThat(json(identity).toString()).doesNotContain(cookie.getValue(), proof);

        expect(403, mvc.perform(post(LOGOUT).cookie(cookie)));
        expect(403, mvc.perform(post(LOGOUT).cookie(cookie).header(CLIENT, "browser")));
        expect(403, mvc.perform(post(LOGOUT).cookie(cookie).header(CLIENT, "browser").header(CSRF, "wrong")));
        expect(403, mvc.perform(post(LOGOUT).cookie(cookie).header(CLIENT, "browser").header(CSRF, proof)
                .header("Sec-Fetch-Site", "same-site")));
        expect(401, mvc.perform(get("/api/me").cookie(cookie).header("Authorization", "Bearer wrong")));
        String other = teacherToken();
        expect(403, mvc.perform(post(LOGOUT).cookie(new Cookie("sms-session", other))
                .header(CLIENT, "browser").header(CSRF, proof)));

        var logout = mvc.perform(post(LOGOUT).cookie(cookie).header(CLIENT, "browser").header(CSRF, proof));
        ok(logout);
        assertThat(logout.andReturn().getResponse().getHeader("Set-Cookie")).contains("Max-Age=0");
        expect(401, getReq("/api/me", cookie.getValue()));
        ok(getReq("/api/me", other));
    }

    @Test void noBrowserMayRequestRawBearerOrSubmitCrossSiteCredentials() throws Exception {
        expect(403, mvc.perform(post(LOGIN).contentType(MediaType.APPLICATION_JSON).content(INPUT)
                .header("Sec-Fetch-Site", "same-origin")));
        expect(403, mvc.perform(post(LOGIN).contentType(MediaType.APPLICATION_JSON).content(INPUT)
                .header(CLIENT, "browser").header("Sec-Fetch-Site", "cross-site")));
        expect(403, mvc.perform(post("/api/auth/recover").contentType(MediaType.APPLICATION_JSON).content("{}")
                .header("Sec-Fetch-Site", "same-site").header(CLIENT, "browser")));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM auth_session", Integer.class)).isZero();
        assertThat(teacherToken()).hasSize(43);
    }

    @Test void browserRegistrationUsesSameCookieFlow() throws Exception {
        var created = mvc.perform(post("/api/auth/register").header(CLIENT, "browser")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"sno\":\"2026010408\",\"name\":\"龚悦\",\"password\":\"abc123456789XYZ\"}"));
        assertThat(ok(created).has("token")).isFalse();
        assertThat(created.andReturn().getResponse().getHeader("Set-Cookie")).contains("HttpOnly", "SameSite=Strict");
    }
}
