package com.example.sms.course.dto;

import jakarta.validation.constraints.NotBlank;

/** 新建课程请求（code 与 name 创建后不可修改，BR07）。 */
public record CreateCourseRequest(
        @NotBlank(message = "课程代码不能为空") String code,
        @NotBlank(message = "课程名称不能为空") String name, String coverKey) {
}
