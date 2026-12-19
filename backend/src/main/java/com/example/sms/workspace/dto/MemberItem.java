package com.example.sms.workspace.dto;

/**
 * 成员行。
 *
 * @param joinedClassName 加入时的班级名（快照，学生转班后不变，BR05）
 * @param hasDraftScore   已有草稿成绩 → 不能直接移除
 */
public record MemberItem(String studentId, String sno, String name, String groupId,
                         String joinedClassName, boolean hasDraftScore, String examState, boolean hasComponents,
                         String rosterVersion) {
}
