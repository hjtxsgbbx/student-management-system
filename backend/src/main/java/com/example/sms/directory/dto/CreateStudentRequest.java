package com.example.sms.directory.dto;

/**
 * 添加学生请求。
 *
 * @param dryRun true 时只做账号预览，不落库（E4-6.beforeCreate）
 */
public record CreateStudentRequest(String name, String sno, String classId, Boolean dryRun) {
}
