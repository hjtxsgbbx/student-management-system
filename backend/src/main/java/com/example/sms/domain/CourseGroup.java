package com.example.sms.domain;

import java.time.LocalDateTime;

/** 课程内的班级分组：classId／classNameSnapshot 是<b>加入时</b>的快照，转班不变（BR05）。 */
public class CourseGroup {

    private String groupId;
    private String courseId;
    private String classId;
    private String classNameSnapshot;
    private LocalDateTime createdAt;

    public String getGroupId() {
        return groupId;
    }

    public void setGroupId(String groupId) {
        this.groupId = groupId;
    }

    public String getCourseId() {
        return courseId;
    }

    public void setCourseId(String courseId) {
        this.courseId = courseId;
    }

    public String getClassId() {
        return classId;
    }

    public void setClassId(String classId) {
        this.classId = classId;
    }

    public String getClassNameSnapshot() {
        return classNameSnapshot;
    }

    public void setClassNameSnapshot(String classNameSnapshot) {
        this.classNameSnapshot = classNameSnapshot;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(LocalDateTime createdAt) {
        this.createdAt = createdAt;
    }
}
