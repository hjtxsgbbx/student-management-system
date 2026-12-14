package com.example.sms.workspace.dto;

import java.math.BigDecimal;

/**
 * 成绩单里的一行。
 *
 * @param score 数值成绩，含 0 分。无分数时结合 examState 判断录入状态。
 */
public record ScoreCell(String studentId, String sno, String name, BigDecimal score, String feedback,
                        int feedbackVersion, String examState) {
}
