package com.example.sms.workspace.dto;

/** 课程工作台侧栏的一个班级分组（加入时快照）。 */
public record GroupItem(String groupId, String scoresheetId, String classId, String className,
                        int memberCount, boolean confirmed) {
}
