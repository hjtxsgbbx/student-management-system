package com.example.sms.auth;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.AsyncHandlerInterceptor;
import org.springframework.web.servlet.HandlerMapping;

/**
 * 认证拦截器：每个受保护接口都先过这里。
 *
 * <p>会话失效返回 401 UNAUTHORIZED（页面据此回登录页，且不显示任何业务数据）；
 * 越权由各 Service 判断角色与归属后返回 403 FORBIDDEN。
 */
@Component
public class AuthInterceptor implements AsyncHandlerInterceptor {

    private final TokenStore tokenStore;
    private final BrowserSession browser;
    private static final String COOKIE_TOKEN = AuthInterceptor.class.getName() + ".cookie";

    public AuthInterceptor(TokenStore tokenStore, BrowserSession browser) {
        this.tokenStore = tokenStore;
        this.browser = browser;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler)
            throws Exception {
        response.setHeader("Cache-Control", "no-store");
        if (request.getHeader("Authorization") == null && request.getHeader("X-Token") == null) {
            request.setAttribute(COOKIE_TOKEN, browser.authenticate(request));
        }
        boolean passive="/api/live".equals(request.getAttribute(HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE))
                || ("GET".equals(request.getMethod()) && "1".equals(request.getHeader("X-Folio-Background")));
        CurrentUser user = passive ? tokenStore.inspect(extractToken(request)) : tokenStore.resolve(extractToken(request));
        if (user == null) {
            writeUnauthorized(response);
            return false;
        }
        AuthContext.set(user);
        return true;
    }

    @Override
    public void afterConcurrentHandlingStarted(HttpServletRequest request, HttpServletResponse response, Object handler) {
        AuthContext.clear();
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response,
                                Object handler, Exception ex) {
        AuthContext.clear();
    }

    static boolean usingCookie(HttpServletRequest request) {
        return request.getAttribute(COOKIE_TOKEN) != null;
    }

    /** Explicit credentials take precedence, even when invalid. */
    public static String extractToken(HttpServletRequest request) {
        if (usingCookie(request)) return (String) request.getAttribute(COOKIE_TOKEN);
        String header = request.getHeader("Authorization");
        if (header != null && header.startsWith("Bearer ")) {
            return header.substring(7).trim();
        }
        String fallback = request.getHeader("X-Token");
        return fallback == null ? null : fallback.trim();
    }

    private void writeUnauthorized(HttpServletResponse response) throws Exception {
        response.setStatus(HttpStatus.UNAUTHORIZED.value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        response.getWriter().write(
                "{\"code\":401,\"error\":\"UNAUTHORIZED\",\"message\":\"登录已过期，请重新登录\"}");
    }
}
