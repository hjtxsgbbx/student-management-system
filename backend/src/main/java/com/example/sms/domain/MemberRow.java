package com.example.sms.domain;

import java.math.BigDecimal;

/** 课程成员行：学生 + 加入时班级 + 当前分数。 */
public class MemberRow {

    private String rosterVersion;
    public String getRosterVersion() { return rosterVersion; }
    public void setRosterVersion(String value) { rosterVersion = value; }

    private String studentId;
    private String sno;
    private String name;
    private String groupId;
    private String joinedClassName;
    private BigDecimal score;
    private String examState;
    private boolean componentData;

    public boolean hasComponents() { return componentData; }
    public void setComponentData(boolean componentData) { this.componentData = componentData; }
    public String getExamState() { return examState; }
    public void setExamState(String examState) { this.examState = examState; }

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

    public String getGroupId() {
        return groupId;
    }

    public void setGroupId(String groupId) {
        this.groupId = groupId;
    }

    public String getJoinedClassName() {
        return joinedClassName;
    }

    public void setJoinedClassName(String joinedClassName) {
        this.joinedClassName = joinedClassName;
    }

    public BigDecimal getScore() {
        return score;
    }

    public void setScore(BigDecimal score) {
        this.score = score;
    }
}
