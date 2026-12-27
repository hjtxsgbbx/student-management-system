package com.example.sms.workspace.dto;

import java.util.List;

/**
 * 基础教学提交全班，扩展教学可只提交编辑过的行。
 *
 * @param version 必填：客户端读到的版本号，用于并发冲突判断（BR12）
 * @param editedStudentIds 有值时只允许这些学生的分数发生变化。旧客户端省略时按完整请求处理。
 */
public record SaveScoresRequest(Integer version, List<ScoreInput> scores, List<String> editedStudentIds) {
    public SaveScoresRequest(Integer version, List<ScoreInput> scores) {
        this(version, scores, null);
    }
}
