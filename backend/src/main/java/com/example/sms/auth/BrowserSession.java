package com.example.sms.auth;

import com.example.sms.auth.dto.LoginResponse;
import com.example.sms.common.ApiException;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseCookie;
import org.springframework.stereotype.Component;
import org.springframework.web.cors.CorsUtils;

/** Same-origin browser sessions. Only non-browser clients receive raw Bearer credentials. */
@Component
public class BrowserSession {
    private static final String CSRF = "X-CSRF-Token";
    private final boolean production;

    public BrowserSession(Environment environment) {
        production = environment.matchesProfiles("prod");
    }

    private boolean secure(HttpServletRequest request) {
        return production || request.isSecure();
    }

    private String name(HttpServletRequest request) {
        return secure(request) ? "__Host-sms-session" : "sms-session";
    }

    private void write(HttpServletRequest request, HttpServletResponse response, String value) {
        var cookie = ResponseCookie.from(name(request), value).httpOnly(true).secure(secure(request))
                .sameSite("Strict").path(secure(request) ? "/" : "/api");
        if (value.isEmpty()) cookie.maxAge(0);
        response.addHeader(HttpHeaders.SET_COOKIE, cookie.build().toString());
    }

    /** Also checks login/register/recovery, before a user has an authenticated CSRF value. */
    boolean browser(HttpServletRequest request) {
        boolean marked = "browser".equals(request.getHeader("X-SMS-Client"));
        String site = request.getHeader("Sec-Fetch-Site");
        if (CorsUtils.isCorsRequest(request) || (site != null && !"same-origin".equals(site)) ||
                (!marked && (site != null || request.getHeader("Origin") != null || cookieToken(request) != null))) {
            throw forbidden();
        }
        return marked;
    }

    Object login(LoginResponse result, boolean browser, HttpServletRequest request, HttpServletResponse response) {
        if (!browser) return result;
        write(request, response, result.token());
        return Map.of("user", result.user(), "redirectTo", result.redirectTo());
    }

    private String cookieToken(HttpServletRequest request) {
        Cookie[] cookies = request.getCookies();
        if (cookies != null) {
            for (Cookie cookie : cookies) if (cookie.getName().equals(name(request))) return cookie.getValue();
        }
        return null;
    }

    String authenticate(HttpServletRequest request) {
        String token = cookieToken(request);
        if (token == null) return null;
        if (!browser(request)) throw forbidden();
        String proof = request.getHeader(CSRF);
        // Reject stale tabs even for reads if they carry a different session's proof.
        if (proof != null || !request.getMethod().equals("GET")) {
            if (proof == null || !MessageDigest.isEqual(csrf(token).getBytes(StandardCharsets.US_ASCII),
                    proof.getBytes(StandardCharsets.US_ASCII))) throw forbidden();
        }
        return token;
    }

    void identity(HttpServletRequest request, HttpServletResponse response) {
        if (AuthInterceptor.usingCookie(request)) {
            response.setHeader(CSRF, csrf(AuthInterceptor.extractToken(request)));
        }
    }

    void clear(HttpServletRequest request, HttpServletResponse response) {
        if (AuthInterceptor.usingCookie(request)) write(request, response, "");
    }

    private static String csrf(String token) {
        return TokenStore.digest("browser-csrf:" + token);
    }

    private static ApiException forbidden() {
        return ApiException.of(HttpStatus.FORBIDDEN, "CSRF_INVALID", "会话验证失败，请刷新页面后重试");
    }
}
