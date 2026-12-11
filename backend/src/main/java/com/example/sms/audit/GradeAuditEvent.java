package com.example.sms.audit;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** Stored snapshots: list queries never replace historical names with live directory data. */
public record GradeAuditEvent(String eventId, String requestId, String action,
                              String courseId, String courseCode, String courseName,
                              String groupId, String className, String scoresheetId,
                              String studentId, String sno, String studentName,
                              String actorId, String actorName,
                              BigDecimal beforeScore, BigDecimal afterScore,
                              String beforeNote, String afterNote,
                              int fromVersion, int toVersion, LocalDateTime recordedAt) {}
