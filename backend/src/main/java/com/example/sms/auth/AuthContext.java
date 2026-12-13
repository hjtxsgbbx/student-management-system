package com.example.sms.auth;

import com.example.sms.common.ApiException;
import com.example.sms.common.Role;
import org.springframework.http.HttpStatus;

/**
 * 当前请求的身份上下文（ThreadLocal）。
 *
 * <p>授权校验一律在服务端完成——隐藏按钮只影响观感，不算防线（X-01）。
 */
public final class AuthContext {

    private static final ThreadLocal<CurrentUser> HOLDER = new ThreadLocal<>();

    private AuthContext() {
    }

    static void set(CurrentUser user) {
        HOLDER.set(user);
    }

    public static CurrentUser get() {
        return HOLDER.get();
    }

    /** 未登录 / 会话过期：401 UNAUTHORIZED。 */
    public static CurrentUser require() {
        CurrentUser user = HOLDER.get();
        if (user == null) {
            throw ApiException.of(HttpStatus.UNAUTHORIZED, "UNAUTHORIZED", "登录已过期，请重新登录");
        }
        return user;
    }

    /** 需要教师身份：学生来访问教师接口 → 403 FORBIDDEN，且响应体不含任何业务数据。 */
    public static CurrentUser requireTeacher() {
        CurrentUser user = require();
        if (!user.isTeacher()) {
            throw forbidden();
        }
        return user;
    }

    /** 班级和学生建档由任课教师与本校教务共享。 */
    public static void requireDirectoryStaff() {
        CurrentUser user = require();
        if (user.role() != Role.ADMIN && !user.isTeacher()) throw forbidden();
    }

    /** 需要学生身份。 */
    public static CurrentUser requireStudent() {
        CurrentUser user = require();
        if (!user.isStudent()) {
            throw forbidden();
        }
        return user;
    }

    public static ApiException forbidden() {
        return ApiException.of(HttpStatus.FORBIDDEN, "FORBIDDEN", "当前身份无权访问该资源");
    }

    static void clear() {
        HOLDER.remove();
    }
}
