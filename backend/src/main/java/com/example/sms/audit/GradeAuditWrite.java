package com.example.sms.audit;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** Only business changes enter the audit insert; contextual names are selected in SQL. */
public record GradeAuditWrite(String eventId, String requestId, String action,
                              String actorId, String scoresheetId, String studentId,
                              BigDecimal beforeScore, BigDecimal afterScore,
                              String beforeNote, String afterNote,
                              int fromVersion, int toVersion, LocalDateTime recordedAt) {}
