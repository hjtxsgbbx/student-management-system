package com.example.sms.directory.dto;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * 一次性凭据（BR04）：只在创建结果里出现一次，之后目录与列表都不再显示。
 *
 * @param baseName      账号基础名（被占用时才给）
 * @param baseNameTaken 基础名是否被占用（占用时最终 loginName 带后缀）
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record AccountInfo(String loginName, String initialPassword, boolean showOnce,
                          String baseName, Boolean baseNameTaken) {
}
