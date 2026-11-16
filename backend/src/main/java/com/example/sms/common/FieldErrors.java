package com.example.sms.common;

import java.util.LinkedHashMap;
import java.util.Map;

/** 字段级错误的构造器：{ field, value?, reason }。 */
public final class FieldErrors {

    private FieldErrors() {
    }

    public static Map<String, Object> of(String field, String reason) {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("field", field);
        row.put("reason", reason);
        return row;
    }

    public static Map<String, Object> of(String field, Object value, String reason) {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("field", field);
        row.put("value", value);
        row.put("reason", reason);
        return row;
    }

    /** 成绩非法里的行级错误：{ studentId, sno, name, value, reason }。 */
    public static Map<String, Object> scoreRow(String studentId, String sno, String name,
                                               Object value, String reason) {
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("studentId", studentId);
        row.put("sno", sno);
        row.put("name", name);
        row.put("value", value);
        row.put("reason", reason);
        return row;
    }
}
