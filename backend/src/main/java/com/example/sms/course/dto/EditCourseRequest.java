package com.example.sms.course.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** A teacher can correct a course before the office assigns it to a term. */
public record EditCourseRequest(
        @NotBlank @Pattern(regexp="[A-Z0-9-]{2,20}") String code,
        @NotBlank @Size(max=100) String name,
        @NotBlank @Size(max=20) String expectedCode,
        @NotBlank @Size(max=100) String expectedName) {}
