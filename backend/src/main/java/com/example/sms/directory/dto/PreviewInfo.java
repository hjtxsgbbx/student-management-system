package com.example.sms.directory.dto;

/**
 * 添加学生前的账号预览（不落库，E4-6.beforeCreate）。
 *
 * @param initialPassword 预览时写「创建成功后一次性显示」，不提前给出真实口令
 */
public record PreviewInfo(String loginName, String initialPassword, String classId, String className) {
}
