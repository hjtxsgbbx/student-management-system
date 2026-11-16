package com.example.sms.common;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;

/** 400 VALIDATION_FAILED 的统一构造：字段级错误必须落在字段上（P3-06）。 */
public final class ValidationEx {

    private ValidationEx() {
    }

    public static ApiException failed(String message, List<Map<String, Object>> fieldErrors) {
        Map<String, Object> details = new LinkedHashMap<>();
        details.put("fieldErrors", fieldErrors);
        return ApiException.withDetails(HttpStatus.BAD_REQUEST, "VALIDATION_FAILED", message, details);
    }

    public static ApiException field(String field, Object value, String reason) {
        return failed(reason, List.of(FieldErrors.of(field, value, reason)));
    }
}
