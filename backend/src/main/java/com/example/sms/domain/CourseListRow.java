package com.example.sms.domain;

import java.time.LocalDateTime;

/** 「我的课程」列表行：课程 + 三项统计（BR13 口径在 SQL 里算）。 */
public class CourseListRow {

    private String coverKey;
    public String getCoverKey() { return coverKey; }
    public void setCoverKey(String value) { coverKey = value; }

    private int coverRevision;
    public int getCoverRevision() { return coverRevision; }
    public void setCoverRevision(int value) { coverRevision = value; }

    private String courseId;
    private String code;
    private String sectionCode;
    public String getSectionCode() { return sectionCode; }
    public void setSectionCode(String value) { sectionCode = value; }
    private String termTitle;
    public String getTermTitle() { return termTitle; }
    public void setTermTitle(String value) { termTitle = value; }
    private String name;
    private String ownerTeacherId;
    private String ownerName;
    private LocalDateTime createdAt;
    private Integer totalStudents;
    private Integer notRecorded;
    private Integer failed;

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

    public String getOwnerName() {
        return ownerName;
    }

    public void setOwnerName(String ownerName) {
        this.ownerName = ownerName;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(LocalDateTime createdAt) {
        this.createdAt = createdAt;
    }

    public Integer getTotalStudents() {
        return totalStudents;
    }

    public void setTotalStudents(Integer totalStudents) {
        this.totalStudents = totalStudents;
    }

    public Integer getNotRecorded() {
        return notRecorded;
    }

    public void setNotRecorded(Integer notRecorded) {
        this.notRecorded = notRecorded;
    }

    public Integer getFailed() {
        return failed;
    }

    public void setFailed(Integer failed) {
        this.failed = failed;
    }
}
