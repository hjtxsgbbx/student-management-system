package com.example.sms.domain;

import java.time.LocalDateTime;

/** 课程成员。joinedClassId／joinedClassName 为加入时快照（BR05）。 */
public class CourseMember {

    private String courseId;
    private String studentId;
    private String groupId;
    private String joinedClassId;
    private String joinedClassName;
    private LocalDateTime joinedAt;

    public String getCourseId() {
        return courseId;
    }

    public void setCourseId(String courseId) {
        this.courseId = courseId;
    }

    public String getStudentId() {
        return studentId;
    }

    public void setStudentId(String studentId) {
        this.studentId = studentId;
    }

    public String getGroupId() {
        return groupId;
    }

    public void setGroupId(String groupId) {
        this.groupId = groupId;
    }

    public String getJoinedClassId() {
        return joinedClassId;
    }

    public void setJoinedClassId(String joinedClassId) {
        this.joinedClassId = joinedClassId;
    }

    public String getJoinedClassName() {
        return joinedClassName;
    }

    public void setJoinedClassName(String joinedClassName) {
        this.joinedClassName = joinedClassName;
    }

    public LocalDateTime getJoinedAt() {
        return joinedAt;
    }

    public void setJoinedAt(LocalDateTime joinedAt) {
        this.joinedAt = joinedAt;
    }
}
