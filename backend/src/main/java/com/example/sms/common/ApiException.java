package com.example.sms.common;

import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.HttpStatus;

/**
 * 业务异常：统一映射为 {@code { code, error, message, ...details }}。
 *
 * <p>设计稿要求错误响应体不得夹带任何业务数据（X-01 越权被拒），
 * 因此 details 只放错误上下文（关联关系、冲突字段），不放实体内容。
 */
public class ApiException extends RuntimeException {

    private final HttpStatus status;
    private final String error;
    private final Map<String, Object> details;

    public ApiException(HttpStatus status, String error, String message, Map<String, Object> details) {
        super(message);
        this.status = status;
        this.error = error;
        this.details = details == null ? new LinkedHashMap<>() : new LinkedHashMap<>(details);
    }

    public static ApiException of(HttpStatus status, String error, String message) {
        return new ApiException(status, error, message, null);
    }

    public static ApiException withDetails(HttpStatus status, String error, String message,
                                          Map<String, Object> details) {
        return new ApiException(status, error, message, details);
    }

    public HttpStatus getStatus() {
        return status;
    }

    public String getError() {
        return error;
    }

    public Map<String, Object> getDetails() {
        return details;
    }
}
