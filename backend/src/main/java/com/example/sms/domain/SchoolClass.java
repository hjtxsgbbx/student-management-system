package com.example.sms.domain;

import java.time.LocalDateTime;

/** 班级（共享目录：全体教师共同维护，BR01／BR02）。 */
public class SchoolClass {

    private String classId;
    private String name;
    private Integer studentCount;
    private LocalDateTime createdAt;

    public String getClassId() {
        return classId;
    }

    public void setClassId(String classId) {
        this.classId = classId;
    }

    public String getName() {
        return name;
    }

    public void setName(String name) {
        this.name = name;
    }

    public Integer getStudentCount() {
        return studentCount;
    }

    public void setStudentCount(Integer studentCount) {
        this.studentCount = studentCount;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(LocalDateTime createdAt) {
        this.createdAt = createdAt;
    }
}
