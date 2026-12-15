package com.example.sms.domain;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** 学生侧「本人已加入的课程」行。status 为成绩单状态，决定能否下发分数（BR15）。 */
public class StudentCourseRow {

    private String coverKey;
    public String getCoverKey() { return coverKey; }
    public void setCoverKey(String value) { coverKey = value; }

    private String courseId;
    private String code;
    private String termTitle;
    public String getTermTitle() { return termTitle; }
    public void setTermTitle(String value) { termTitle = value; }
    private String name;
    private String sheetStatus;
    private BigDecimal score;
    private String feedback;
    private String examState;
    private LocalDateTime confirmedAt;

    public LocalDateTime getConfirmedAt() { return confirmedAt; }
    public void setConfirmedAt(LocalDateTime confirmedAt) { this.confirmedAt = confirmedAt; }

    public String getExamState() { return examState; }
    public void setExamState(String examState) { this.examState = examState; }

    public String getFeedback() { return feedback; }
    public void setFeedback(String feedback) { this.feedback = feedback; }

    public String getCourseId() {
        return courseId;
    }

    public void setCourseId(String courseId) {
        this.courseId = courseId;
    }

    public String getCode() {
        return code;
    }

    public void setCode(String code) {
        this.code = code;
    }

    public String getName() {
        return name;
    }

    public void setName(String name) {
        this.name = name;
    }

    public String getSheetStatus() {
        return sheetStatus;
    }

    public void setSheetStatus(String sheetStatus) {
        this.sheetStatus = sheetStatus;
    }

    public BigDecimal getScore() {
        return score;
    }

    public void setScore(BigDecimal score) {
        this.score = score;
    }
}
