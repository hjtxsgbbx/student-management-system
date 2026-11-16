package com.example.sms.auth;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * 认证拦截器：每个受保护接口都先过这里。
 *
 * <p>会话失效返回 401 UNAUTHORIZED（页面据此回登录页，且不显示任何业务数据）；
 * 越权由各 Service 判断角色与归属后返回 403 FORBIDDEN。
 */
@Component
public class AuthInterceptor implements HandlerInterceptor {

    private final TokenStore tokenStore;

    public AuthInterceptor(TokenStore tokenStore) {
        this.tokenStore = tokenStore;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler)
            throws Exception {
        CurrentUser user = tokenStore.resolve(extractToken(request));
        if (user == null) {
            writeUnauthorized(response);
            return false;
        }
        AuthContext.set(user);
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response,
                                Object handler, Exception ex) {
        AuthContext.clear();
    }

    /** 支持 Authorization: Bearer &lt;token&gt;，也接受 X-Token（便于 curl 演示）。 */
    static String extractToken(HttpServletRequest request) {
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
