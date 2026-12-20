package com.example.sms.auth;

import com.example.sms.auth.dto.AssistedRecoveryRequest;
import com.example.sms.auth.dto.ChangePasswordRequest;
import com.example.sms.auth.dto.LoginRequest;
import com.example.sms.auth.dto.MeResponse;
import com.example.sms.auth.dto.RegisterRequest;
import com.example.sms.common.Role;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 认证接口（E1-1、E1-2／E2-1）。
 *
 * <p>退出接口是设计稿未列出的补充项：外壳的「退出」需要它，
 * 且必须遵守 BR14——只清当前客户端，不声称全局登出。
 */
@RestController
@RequestMapping("/api")
public class AuthController {

    private static final Pattern SESSION_ID = Pattern.compile("[a-f0-9]{32}");
    private final AuthService authService;
    private final BrowserSession browser;
    private final AuthAttempts attempts;

    private final com.example.sms.common.LiveUpdates live;

    public AuthController(AuthService authService, BrowserSession browser, AuthAttempts attempts,
                          com.example.sms.common.LiveUpdates live) {
        this.live = live;
        this.authService = authService;
        this.browser = browser;
        this.attempts = attempts;
    }

    @PostMapping("/auth/login")
    public Object login(@Valid @RequestBody LoginRequest request, HttpServletRequest http, HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        boolean cookie = browser.browser(http);
        var result = attempts.check("login", request.loginName(), http, response, () -> authService.login(request));
        return browser.login(result, cookie, http, response);
    }

    /** E1-3：学生自助注册（凭学号 + 姓名匹配教师维护的名单，注册即登录）。 */
    @PostMapping("/auth/register")
    public Object register(@RequestBody RegisterRequest request, HttpServletRequest http, HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        boolean cookie = browser.browser(http);
        return browser.login(authService.register(request), cookie, http, response);
    }

    public record IssueRequest(String currentPassword) {}
    public record RecoveryRequest(String loginName, String code, String newPassword) {}

    @PostMapping("/auth/recovery-code")
    public Map<String, Object> issueCode(@RequestBody IssueRequest request, HttpServletRequest http,
                                         HttpServletResponse response) {
        CurrentUser user = AuthContext.require();
        return attempts.check("reauth", user.loginName(), http, response,
                () -> authService.issueCode(user, request.currentPassword(), AuthInterceptor.extractToken(http)));
    }

    @PostMapping("/auth/assisted-recovery")
    public Map<String, Object> assistedRecovery(@RequestBody AssistedRecoveryRequest request, HttpServletRequest http,
                                                HttpServletResponse response) {
        CurrentUser operator = AuthContext.require();
        if (operator.role() != Role.ADMIN) throw AuthContext.forbidden();
        return attempts.check("reauth", operator.loginName(), http, response,
                () -> authService.assistedRecovery(operator, request, AuthInterceptor.extractToken(http)));
    }

    @PostMapping("/auth/recover")
    public Map<String, Object> recover(@RequestBody RecoveryRequest request, HttpServletRequest http,
                                       HttpServletResponse response) {
        response.setHeader("Cache-Control", "no-store");
        browser.browser(http);
        var result = attempts.check("recover", request.loginName(), http, response,
                () -> authService.recover(request.loginName(), request.code(), request.newPassword()));
        attempts.recovered(request.loginName());
        return result;
    }

    @GetMapping("/auth/options")
    public Map<String, Object> options() { return authService.options(); }

    @GetMapping("/auth/sessions")
    public Map<String, Object> sessions(HttpServletRequest request) {
        return authService.sessions(AuthContext.require(), AuthInterceptor.extractToken(request));
    }

    @DeleteMapping("/auth/sessions/{sessionId}")
    public Map<String, Object> revokeSession(@PathVariable String sessionId, HttpServletRequest request,
                                             HttpServletResponse response) {
        if (!SESSION_ID.matcher(sessionId).matches()) {
            throw com.example.sms.common.ApiException.of(org.springframework.http.HttpStatus.NOT_FOUND,
                    "NOT_FOUND", "会话不存在或已经撤销");
        }
        var result = authService.revokeSession(AuthContext.require(), sessionId, AuthInterceptor.extractToken(request));
        if (Boolean.TRUE.equals(result.get("current"))) browser.clear(request, response);
        return result;
    }

    @PostMapping("/auth/sessions/revoke-others")
    public Map<String, Object> revokeOthers(HttpServletRequest request) {
        return authService.revokeOtherSessions(AuthContext.require(), AuthInterceptor.extractToken(request));
    }

    @PutMapping("/auth/password")
    public Map<String, Object> changePassword(@RequestBody ChangePasswordRequest request, HttpServletRequest http,
                                              HttpServletResponse response) {
        CurrentUser user = AuthContext.require();
        var result = attempts.check("reauth", user.loginName(), http, response,
                () -> authService.changePassword(user, request, AuthInterceptor.extractToken(http)));
        browser.clear(http, response);
        return result;
    }

    @GetMapping("/me")
    public MeResponse me(HttpServletRequest request, HttpServletResponse response) {
        browser.identity(request, response);
        var cursor=live.current(AuthContext.require());
        response.setHeader("X-Folio-Live",cursor.lessons()+","+cursor.grades()+","+cursor.calendar());
        return authService.me(AuthContext.require());
    }

    @PostMapping("/auth/logout")
    public Map<String, Object> logout(HttpServletRequest request, HttpServletResponse response) {
        authService.logout(AuthInterceptor.extractToken(request));
        browser.clear(request, response);
        return Map.of("loggedOut", true);
    }
}
