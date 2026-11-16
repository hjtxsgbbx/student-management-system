package com.example.sms.workspace.dto;

import java.math.BigDecimal;

/** 暂存请求里的一行；score 为 null 表示清空回「未录入」，不是记 0 分。 */
public record ScoreInput(String studentId, BigDecimal score) {
}
