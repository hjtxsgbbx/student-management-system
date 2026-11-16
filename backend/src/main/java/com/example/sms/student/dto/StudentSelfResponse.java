package com.example.sms.student.dto;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * GET /api/student/me 的响应。
 *
 * <p>className 是<b>当前班级</b>，不是加入课程时的历史分组（BR05／BR15）。
 * 未分班时 classId／className 必须为 null 且 classLabel 为「未分班」，不能留空白。
 *
 * @param previousClassName 转班态才有，用于说明
 * @param classLabel        兜底文案，未分班时为「未分班」
 */
public record StudentSelfResponse(String studentId, String sno, String name,
                                  String classId, String className,
                                  @JsonInclude(JsonInclude.Include.NON_NULL) String classLabel,
                                  @JsonInclude(JsonInclude.Include.NON_NULL) String previousClassName) {
}
