package com.example.sms.domain;

/** 课程工作台的班级分组行（含对应成绩单）。 */
public class GroupRow {

    private String groupId;
    private String scoresheetId;
    private String classId;
    private String className;
    private String status;
    private Integer memberCount;

    public String getGroupId() {
        return groupId;
    }

    public void setGroupId(String groupId) {
        this.groupId = groupId;
    }

    public String getScoresheetId() {
        return scoresheetId;
    }

    public void setScoresheetId(String scoresheetId) {
        this.scoresheetId = scoresheetId;
    }

    public String getClassId() {
        return classId;
    }

    public void setClassId(String classId) {
        this.classId = classId;
    }

    public String getClassName() {
        return className;
    }

    public void setClassName(String className) {
        this.className = className;
    }

    public String getStatus() {
        return status;
    }

    public void setStatus(String status) {
        this.status = status;
    }

    public Integer getMemberCount() {
        return memberCount;
    }

    public void setMemberCount(Integer memberCount) {
        this.memberCount = memberCount;
    }
}
