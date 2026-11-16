package com.example.sms.common;

import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;

/**
 * 时间口径：库里存 DATETIME（本地时间），对外输出必须带时区偏移，
 * 形如 {@code 2026-09-27T15:42:00+08:00}（设计稿 $conventions.timeType）。
 */
public final class Times {

    private Times() {
    }

    public static OffsetDateTime of(LocalDateTime local) {
        return local == null ? null : local.atZone(ZoneId.systemDefault()).toOffsetDateTime();
    }

    public static LocalDateTime now() {
        return LocalDateTime.now();
    }
}
