package com.example.sms.auth;

import com.example.sms.common.Role;

/** 已认证的当前身份。role 由服务器按凭据判定（BR01）。 */
public record CurrentUser(String userId, String loginName, String name, Role role, String department) {

    public boolean isTeacher() {
        return role == Role.TEACHER;
    }

    public boolean isStudent() {
        return role == Role.STUDENT;
    }
}
