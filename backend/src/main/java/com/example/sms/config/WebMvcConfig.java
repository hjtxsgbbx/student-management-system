package com.example.sms.config;

import com.example.sms.auth.AuthInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.ViewControllerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/** 注册认证拦截器；登录接口与 H2 控制台放行。 */
@Configuration
public class WebMvcConfig implements WebMvcConfigurer {

    private final AuthInterceptor authInterceptor;

    /**
     * 允许跨域的来源（Ant 风格通配）。
     *
     * <p>默认<b>只放行本机</b>：打包后前端与接口同源，本来不需要 CORS；
     * 只有在"前端单独部署"时才用 {@code app.cors.allowed-origin-patterns} 显式配置。
     * 之前默认写的是 {@code "*"} + {@code allowCredentials(true)}，等于任意站点都能带凭据调接口。
     */
    private final String[] allowedOriginPatterns;

    public WebMvcConfig(AuthInterceptor authInterceptor,
                        @Value("${app.cors.allowed-origin-patterns:http://localhost:[*],http://127.0.0.1:[*]}")
                        String[] allowedOriginPatterns) {
        this.authInterceptor = authInterceptor;
        this.allowedOriginPatterns = allowedOriginPatterns;
    }

    @Override
    public void addViewControllers(ViewControllerRegistry registry) {
        // Bookmarks serve only the app shell. The API still resolves the session and role.
        registry.addViewController("/teacher/dashboard").setViewName("forward:/index.html");
        registry.addViewController("/student/grades").setViewName("forward:/index.html");
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(authInterceptor)
                .addPathPatterns("/api/**")
                .excludePathPatterns("/api/auth/login", "/api/auth/register", "/api/auth/options", "/api/auth/recover");
    }

    /** 前端与后端分开部署时才需要跨域；来源由 app.cors.allowed-origin-patterns 控制，默认仅本机。 */
    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/**")
                .allowedOriginPatterns(allowedOriginPatterns)
                .allowedMethods("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
                .allowedHeaders("*")
                .allowCredentials(false);
    }
}
