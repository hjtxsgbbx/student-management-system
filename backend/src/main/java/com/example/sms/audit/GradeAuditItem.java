package com.example.sms.audit;

import com.example.sms.common.Times;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

public record GradeAuditItem(String eventId, String requestId, String action,
                             String courseId, String courseCode, String courseName,
                             String groupId, String className, String scoresheetId,
                             String studentId, String sno, String studentName,
                             String actorId, String actorName,
                             BigDecimal beforeScore, BigDecimal afterScore,
                             String beforeNote, String afterNote,
                             int fromVersion, int toVersion, OffsetDateTime recordedAt) {
    public static GradeAuditItem from(GradeAuditEvent event) {
        return new GradeAuditItem(event.eventId(), event.requestId(), event.action(),
                event.courseId(), event.courseCode(), event.courseName(), event.groupId(),
                event.className(), event.scoresheetId(), event.studentId(), event.sno(),
                event.studentName(), event.actorId(), event.actorName(),
                event.beforeScore(), event.afterScore(), event.beforeNote(), event.afterNote(),
                event.fromVersion(), event.toVersion(), Times.of(event.recordedAt()));
    }
}
