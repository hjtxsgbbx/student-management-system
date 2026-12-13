package com.example.sms.workspace.dto;

import java.util.List;

/**
 * 暂存成绩（只更新提交的学生，未提交的行保持原值）。
 *
 * @param version 必填：客户端读到的版本号，用于并发冲突判断（BR12）
 */
public record SaveScoresRequest(Integer version, List<ScoreInput> scores) {
}
