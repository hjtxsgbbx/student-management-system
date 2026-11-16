package com.example.sms.common;

/**
 * 业务 ID 生成：{@code crs_06}、{@code cls_05} 这类「前缀 + 两位序号」。
 *
 * <p>从当前最大值往后加一，保持与设计稿种子数据同一形态，便于人工核对。
 * 生产环境应换成序列或雪花 ID，避免高并发下重复。
 */
public final class Ids {

    private Ids() {
    }

    public static String next(String prefix, String maxId, int width) {
        int current = 0;
        if (maxId != null && maxId.length() > prefix.length()) {
            String digits = maxId.substring(prefix.length()).replaceAll("[^0-9]", "");
            if (!digits.isEmpty()) {
                try {
                    current = Integer.parseInt(digits);
                } catch (NumberFormatException ignored) {
                    current = 0;
                }
            }
        }
        return prefix + String.format("%0" + width + "d", current + 1);
    }

    /** 用序号表给出的号码拼 ID：prefix + 补零。 */
    public static String ofSequence(String prefix, int value, int width) {
        return prefix + String.format("%0" + width + "d", value);
    }

    /** 学生 ID 由学号推导：2026010107 → stu_0107，与种子数据同规则。 */
    public static String studentIdOf(String sno) {
        if (sno != null && sno.matches("\\d{10}") && sno.startsWith("2026")) {
            return "stu_" + sno.substring(4, 6) + sno.substring(8, 10);
        }
        return null;
    }
}
