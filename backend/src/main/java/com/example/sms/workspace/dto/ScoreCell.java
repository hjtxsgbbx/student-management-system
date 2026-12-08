package com.example.sms.workspace.dto;

import java.math.BigDecimal;

/**
 * 成绩单里的一行。
 *
 * @param score {@code null} 表示<b>未录入</b>，与 0 分是两种不同的事实（BR08）
 */
public record ScoreCell(String studentId, String sno, String name, BigDecimal score, String feedback, int feedbackVersion) {
}
