package com.example.sms.auth.dto;

import jakarta.validation.constraints.NotBlank;

/** 登录请求。口令不回显、不记录日志。 */
public record LoginRequest(
        @NotBlank(message = "登录名不能为空") String loginName,
        @NotBlank(message = "口令不能为空") String password) {
}
