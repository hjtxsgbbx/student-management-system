package com.example.sms.auth.dto;

/** 登录成功：token 用于后续请求，redirectTo 由服务端决定（页面不自行拼路由）。 */
public record LoginResponse(String token, UserSummary user, String redirectTo) {
}
