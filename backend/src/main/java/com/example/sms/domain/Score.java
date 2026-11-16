package com.example.sms.domain;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** 一条分数：score 为 null 表示「未录入」，与 0 分是两种不同的事实（BR08）。 */
public class Score {

    private String scoresheetId;
    private String studentId;
    private BigDecimal score;
    private LocalDateTime updatedAt;

    public String getScoresheetId() {
        return scoresheetId;
    }

    public void setScoresheetId(String scoresheetId) {
        this.scoresheetId = scoresheetId;
    }

    public String getStudentId() {
        return studentId;
    }

    public void setStudentId(String studentId) {
        this.studentId = studentId;
    }

    public BigDecimal getScore() {
        return score;
    }

    public void setScore(BigDecimal score) {
        this.score = score;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }

    public void setUpdatedAt(LocalDateTime updatedAt) {
        this.updatedAt = updatedAt;
    }
}
