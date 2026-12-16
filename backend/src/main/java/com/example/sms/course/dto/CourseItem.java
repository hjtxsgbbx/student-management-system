package com.example.sms.course.dto;

import java.time.OffsetDateTime;

/** 「我的课程」列表行。 */
public record CourseItem(String courseId, String code, String name,
                         String ownerTeacherId, String ownerName,
                         OffsetDateTime createdAt, CourseStats stats, String coverKey, int coverRevision,
                         String termTitle, String sectionCode) {
}
