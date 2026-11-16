package com.example.sms.auth.dto;

import com.example.sms.auth.CurrentUser;

/** 响应里的本人摘要。 */
public record UserSummary(String userId, String loginName, String name, String role) {

    public static UserSummary of(CurrentUser user) {
        return new UserSummary(user.userId(), user.loginName(), user.name(), user.role().name());
    }
}
