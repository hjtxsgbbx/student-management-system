package com.example.sms.auth;

import com.example.sms.auth.dto.LoginRequest;
import com.example.sms.auth.dto.LoginResponse;
import com.example.sms.auth.dto.MeResponse;
import com.example.sms.auth.dto.RegisterRequest;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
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

    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    @PostMapping("/auth/login")
    public LoginResponse login(@Valid @RequestBody LoginRequest request) {
        return authService.login(request);
    }

    /** E1-3：学生自助注册（凭学号 + 姓名匹配教师维护的名单，注册即登录）。 */
    @PostMapping("/auth/register")
    public LoginResponse register(@RequestBody RegisterRequest request) {
        return authService.register(request);
    }

    @GetMapping("/me")
    public MeResponse me() {
        return authService.me(AuthContext.require());
    }

    @PostMapping("/auth/logout")
    public Map<String, Object> logout(HttpServletRequest request) {
        authService.logout(AuthInterceptor.extractToken(request));
        return Map.of("loggedOut", true);
    }
}
