package com.example.sms.campus;

import com.example.sms.common.ValidationEx;

public record PageWindow(int page, int size, int total) {
    public static PageWindow of(int page, int size, int total) {
        if (page < 1 || size < 1 || size > 100) {
            throw ValidationEx.field("page", page, "页码应大于零，每页显示 1 至 100 条");
        }
        int last = total == 0 ? 1 : (total - 1) / size + 1;
        return new PageWindow(Math.min(page, last), size, total);
    }

    public int offset() {
        return (page - 1) * size;
    }
}
