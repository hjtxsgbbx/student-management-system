package com.example.sms.gradebook;

import java.math.BigDecimal;

/** One teacher-owned class snapshot. A null groupId represents a course without groups. */
public record GroupSummary(String courseId, String code, String courseName, String groupId,
                           String className, String status, int members, int recorded,
                           BigDecimal points, int below60, int from60, int from70, int from85, String coverKey,
                           String sectionCode) {}
