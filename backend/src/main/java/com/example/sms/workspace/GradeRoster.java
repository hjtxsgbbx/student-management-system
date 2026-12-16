package com.example.sms.workspace;

import com.example.sms.common.ApiException;
import org.springframework.http.HttpStatus;

/** Compare enrollment snapshots, resolvable members and previously saved grades under the sheet lock. */
public record GradeRoster(int members, int matched, int detached) {
    public static final String MESSAGE = "班级名单为空，或与分组、学生档案、已存成绩不符，请联系教务核对";

    public boolean incomplete() {
        return members == 0 || members != matched || detached != 0;
    }

    public void requireComplete() {
        if (incomplete()) throw conflict();
    }

    public static ApiException conflict() {
        return ApiException.of(HttpStatus.CONFLICT, "ROSTER_INCOMPLETE", MESSAGE);
    }
}
