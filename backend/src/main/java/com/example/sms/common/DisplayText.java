package com.example.sms.common;

/** Normalize new display values without removing joiners or accents from real names. */
public final class DisplayText {
    private DisplayText() {}

    public static String trim(String value) {
        if (value == null) return "";
        int start = 0;
        int end = value.length();
        while (start < end && padding(value.charAt(start))) start++;
        while (end > start && padding(value.charAt(end - 1))) end--;
        String name = value.substring(start, end);
        // Keep joiners, accents and variation selectors in a real name. On their
        // own they cannot identify a student, class or course.
        return name.codePoints().anyMatch(DisplayText::hasBaseGlyph) ? name : "";
    }

    private static boolean hasBaseGlyph(int cp) {
        return switch (Character.getType(cp)) {
            case Character.CONTROL, Character.FORMAT, Character.SPACE_SEPARATOR,
                    Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR, Character.SURROGATE,
                    Character.NON_SPACING_MARK, Character.ENCLOSING_MARK -> false;
            // Hangul fillers and the empty Braille pattern are letters/symbols in Unicode.
            default -> cp != 0x115f && cp != 0x1160 && cp != 0x3164 && cp != 0xffa0 && cp != 0x2800;
        };
    }

    private static boolean padding(char c) {
        // Retain Java trim's control-character handling. Include the browser's
        // non-breaking spaces and BOM, which String.strip() does not remove.
        return c <= ' ' || Character.isSpaceChar(c) || c == '\ufeff';
    }
}
