package com.example.sms.course.dto;

import jakarta.validation.constraints.NotBlank;

/** 新建教师名下尚未归入学期的课程。 */
public record CreateCourseRequest(
        @NotBlank(message = "课程代码不能为空") String code,
        @NotBlank(message = "课程名称不能为空") String name, String coverKey) {
}
