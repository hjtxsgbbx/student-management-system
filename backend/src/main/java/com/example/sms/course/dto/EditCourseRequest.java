package com.example.sms.course.dto;

import com.example.sms.course.CourseName;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import org.hibernate.validator.constraints.CodePointLength;

/** A teacher can correct a course before the office assigns it to a term. */
public record EditCourseRequest(
        @NotBlank @Pattern(regexp="[A-Z0-9-]{2,20}") String code,
        @NotBlank @CodePointLength(max=CourseName.MAX_CODE_POINTS, message="课程名称最多 100 个字符") String name,
        @NotBlank @Size(max=20) String expectedCode,
        @NotBlank @CodePointLength(max=CourseName.MAX_CODE_POINTS) String expectedName) {
    public EditCourseRequest {
        name = CourseName.trim(name);
    }
}
