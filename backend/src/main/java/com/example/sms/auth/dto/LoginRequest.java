package com.example.sms.auth.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** 登录请求。口令不回显、不记录日志。 */
public record LoginRequest(
        @NotBlank(message = "登录名不能为空") @Size(max = 128, message = "登录名过长") String loginName,
        @NotNull(message = "口令不能为空") @Size(min = 1, max = 256, message = "口令长度不正确") String password) {
}
