package com.example.sms.student.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * 学生视角的一门课。
 *
 * <p><b>未公布时 score 与 passStatus 恒为 null</b>，服务端不下发草稿值（BR11／BR15）——
 * 页面拿不到数字，自然也不可能反推成「未通过」。
 *
 * @param publishStatus           PUBLISHED / UNPUBLISHED
 * @param examState               已公布、暂无有效分数的缺考或缓考，补考生效后不再返回
 * @param serverDraftScoreHidden  仅未公布时出现：说明草稿值已被服务端隐藏
 */
public record StudentCourseItem(String courseId, String code, String name, String coverKey,
                                @JsonInclude(JsonInclude.Include.NON_NULL) String termTitle,
                                String publishStatus, BigDecimal score,
                                String passStatus, String statusLabel,
                                @JsonInclude(JsonInclude.Include.NON_NULL)
                                Boolean serverDraftScoreHidden,
                                @JsonInclude(JsonInclude.Include.NON_NULL) String feedback,
                                @JsonInclude(JsonInclude.Include.NON_NULL) String examState,
                                @JsonInclude(JsonInclude.Include.NON_NULL) OffsetDateTime publishedAt) {
}
