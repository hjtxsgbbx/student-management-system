package com.example.sms.domain;

import java.math.BigDecimal;

/** 无分数时，examState 区分缺考、缓考和未录入。 */
public class ScoreRow {

    private String studentId;
    private String sno;
    private String name;
    private BigDecimal score;
    private String examState;
    public String getExamState() { return examState; }
    public void setExamState(String examState) { this.examState = examState; }
    private String feedback;
    private int feedbackVersion;

    public String getFeedback() { return feedback; }
    public void setFeedback(String feedback) { this.feedback = feedback; }
    public int getFeedbackVersion() { return feedbackVersion; }
    public void setFeedbackVersion(int version) { feedbackVersion = version; }

    public String getStudentId() {
        return studentId;
    }

    public void setStudentId(String studentId) {
        this.studentId = studentId;
    }

    public String getSno() {
        return sno;
    }

    public void setSno(String sno) {
        this.sno = sno;
    }

    public String getName() {
        return name;
    }

    public void setName(String name) {
        this.name = name;
    }

    public BigDecimal getScore() {
        return score;
    }

    public void setScore(BigDecimal score) {
        this.score = score;
    }
}
