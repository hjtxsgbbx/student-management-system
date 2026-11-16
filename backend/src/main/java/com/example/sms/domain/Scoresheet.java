package com.example.sms.domain;

import java.time.LocalDateTime;

/** 成绩单。status=CONFIRMED 后整班永久只读（BR10）；version 用于并发冲突判断（BR12）。 */
public class Scoresheet {

    private String scoresheetId;
    private String courseId;
    private String groupId;
    private String status;
    private Integer version;
    private LocalDateTime confirmedAt;
    private String confirmedBy;

    public String getScoresheetId() {
        return scoresheetId;
    }

    public void setScoresheetId(String scoresheetId) {
        this.scoresheetId = scoresheetId;
    }

    public String getCourseId() {
        return courseId;
    }

    public void setCourseId(String courseId) {
        this.courseId = courseId;
    }

    public String getGroupId() {
        return groupId;
    }

    public void setGroupId(String groupId) {
        this.groupId = groupId;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public Integer getVersion() {
        return version;
    }

    public void setVersion(Integer version) {
        this.version = version;
    }

    public LocalDateTime getConfirmedAt() {
        return confirmedAt;
    }

    public void setConfirmedAt(LocalDateTime confirmedAt) {
        this.confirmedAt = confirmedAt;
    }

    public String getConfirmedBy() {
        return confirmedBy;
    }

    public void setConfirmedBy(String confirmedBy) {
        this.confirmedBy = confirmedBy;
    }
}
