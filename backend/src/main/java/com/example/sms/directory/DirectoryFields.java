package com.example.sms.directory;

import com.example.sms.common.DisplayText;
import com.example.sms.common.ValidationEx;

/** Shared input boundaries for preview, account creation and batch imports. */
final class DirectoryFields {
    static final int ID_LENGTH = 32;
    static final int SNO_LENGTH = 32;
    static final int NAME_LENGTH = 64;

    private DirectoryFields() {}

    static String normalize(String value) {
        return DisplayText.trim(value);
    }

    static String required(String raw, String field, String label, String missing, int limit) {
        String value = normalize(raw);
        if (value.isEmpty()) throw ValidationEx.field(field, raw, missing);
        if (tooLong(value, limit)) throw ValidationEx.field(field, raw, lengthMessage(label, limit));
        return value;
    }

    static boolean tooLong(String value, int limit) {
        // Match H2 VARCHAR and JavaScript String.length, including supplementary characters.
        return value.length() > limit;
    }

    static String lengthMessage(String label, int limit) {
        return label + "不能超过 " + limit + " 个长度单位（常用汉字占 1，生僻字可能占 2）";
    }
}
