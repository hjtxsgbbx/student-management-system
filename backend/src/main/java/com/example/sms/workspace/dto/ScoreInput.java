package com.example.sms.workspace.dto;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.math.BigDecimal;

/** 只有显式 JSON null 才清空成绩。缺字段、空串和字符串 "null" 均拒绝。 */
public record ScoreInput(String studentId, BigDecimal score) {
    // Read the decimal token as text to avoid Jackson coercing blank strings to null.
    @JsonCreator
    public static ScoreInput fromJson(@JsonProperty("studentId") String studentId,
                                      @JsonProperty(value = "score", required = true) String score) {
        return new ScoreInput(studentId, score == null ? null : new BigDecimal(score.trim()));
    }
}
