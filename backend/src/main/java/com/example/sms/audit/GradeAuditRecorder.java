package com.example.sms.audit;

import com.example.sms.common.RequestIdFilter;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import com.example.sms.mapper.GradeAuditMapper;
import com.example.sms.workspace.dto.ScoreInput;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Success events are mandatory participants in the caller's business transaction. */
@Service
@Transactional(propagation = Propagation.MANDATORY)
public class GradeAuditRecorder {
    private final GradeAuditMapper audits;

    public GradeAuditRecorder(GradeAuditMapper audits) {
        this.audits = audits;
    }

    public void scoreChanges(String teacherId, Scoresheet sheet, Map<String, ScoreRow> before,
                             List<ScoreInput> inputs, LocalDateTime now) {
        // Preserve the existing last-input-wins contract, with one net event per student.
        Map<String, BigDecimal> after = new LinkedHashMap<>();
        for (ScoreInput input : inputs) after.put(input.studentId(), input.score());
        String requestId = requestId();
        for (var entry : after.entrySet()) {
            BigDecimal previous = before.get(entry.getKey()).getScore();
            BigDecimal next = entry.getValue();
            if (previous == null ? next == null : next != null && previous.compareTo(next) == 0) continue;
            write(GradeAuditAction.SCORE_CHANGED, teacherId, sheet, entry.getKey(), previous, next,
                    null, null, sheet.getVersion(), sheet.getVersion() + 1, now, requestId);
        }
    }

    public void published(String teacherId, Scoresheet sheet, LocalDateTime now) {
        write(GradeAuditAction.SHEET_PUBLISHED, teacherId, sheet, null, null, null,
                null, null, sheet.getVersion(), sheet.getVersion() + 1, now, requestId());
    }

    /** Caller must first lock the sheet, including when no feedback row exists yet. */
    public FeedbackSnapshot feedbackBefore(String teacherId, Scoresheet sheet, String studentId) {
        return audits.findFeedbackForUpdate(teacherId, sheet.getScoresheetId(), studentId);
    }

    public void feedbackChanged(String teacherId, Scoresheet sheet, String studentId,
                                 FeedbackSnapshot before, String after, LocalDateTime now) {
        String oldNote = before == null ? null : before.note();
        if (Objects.equals(oldNote, after)) return;
        int version = before == null ? 0 : before.version();
        write(GradeAuditAction.FEEDBACK_CHANGED, teacherId, sheet, studentId, null, null,
                oldNote, after, version, version + 1, now, requestId());
    }

    private void write(GradeAuditAction action, String teacherId, Scoresheet sheet, String studentId,
                        BigDecimal beforeScore, BigDecimal afterScore, String beforeNote, String afterNote,
                        int fromVersion, int toVersion, LocalDateTime now, String requestId) {
        int inserted = audits.insert(new GradeAuditWrite(id(), requestId, action.name(), teacherId,
                sheet.getScoresheetId(), studentId, beforeScore, afterScore, beforeNote, afterNote,
                fromVersion, toVersion, now));
        if (inserted != 1) throw new IllegalStateException("Audit snapshot was not recorded");
    }

    private static String requestId() {
        String requestId = RequestIdFilter.currentId();
        return requestId == null ? id() : requestId;
    }

    private static String id() {
        return UUID.randomUUID().toString().replace("-", "");
    }
}
