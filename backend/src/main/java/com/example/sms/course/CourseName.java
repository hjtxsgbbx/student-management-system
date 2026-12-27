package com.example.sms.course;

import com.example.sms.common.DisplayText;

/** Normalize only new names. Never change an expected value used for a version check. */
public final class CourseName {
    public static final int MAX_CODE_POINTS = 100;

    private CourseName() {}

    public static boolean tooLong(String name) {
        return name.codePointCount(0, name.length()) > MAX_CODE_POINTS;
    }

    public static String trim(String value) {
        return DisplayText.trim(value);
    }
}
