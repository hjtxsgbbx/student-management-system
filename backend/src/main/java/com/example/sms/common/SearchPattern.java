package com.example.sms.common;

/** Literal fragment for a bound LIKE parameter. The matching SQL must declare ESCAPE '!'. */
public final class SearchPattern {
    private SearchPattern() {}

    public static String literal(String query) {
        if (query == null) return null;
        return query.replace("!", "!!").replace("%", "!%").replace("_", "!_");
    }
}
