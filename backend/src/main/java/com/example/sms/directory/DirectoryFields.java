package com.example.sms.directory;

/** Shared input boundaries for preview and account creation. */
final class DirectoryFields {
    private DirectoryFields() {
    }

    static String normalize(String value) {
        if (value == null) return "";
        int start = 0;
        int end = value.length();
        while (start < end && isBoundary(value.charAt(start))) start++;
        while (end > start && isBoundary(value.charAt(end - 1))) end--;
        return value.substring(start, end);
    }

    private static boolean isBoundary(char value) {
        return value <= ' ' || Character.isWhitespace(value);
    }
}
