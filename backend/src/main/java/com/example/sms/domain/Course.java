package com.example.sms.domain;

import java.time.LocalDateTime;

/** 课程。主键标识教学班，按 ID 查询时 code 优先采用已归档的科目代码。 */
public class Course {

    private Integer offeringRevision;
    public Integer getOfferingRevision() { return offeringRevision; }
    public void setOfferingRevision(Integer value) { offeringRevision = value; }

    private String coverKey;
    public String getCoverKey() { return coverKey; }
    public void setCoverKey(String value) { coverKey = value; }

    private String courseId;
    private String code;
    private String name;
    private String ownerTeacherId;
    private LocalDateTime createdAt;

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

    public String getOwnerTeacherId() {
        return ownerTeacherId;
    }

    public void setOwnerTeacherId(String ownerTeacherId) {
        this.ownerTeacherId = ownerTeacherId;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(LocalDateTime createdAt) {
        this.createdAt = createdAt;
    }
}
