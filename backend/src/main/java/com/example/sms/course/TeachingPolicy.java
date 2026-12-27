package com.example.sms.course;

import com.example.sms.common.ApiException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

/** One deployment-wide policy for teacher edits, office edits and the signed-in UI. */
@Component
public record TeachingPolicy(@Value("${app.core-teaching:false}") boolean coreTeaching) {
    public void requireIdentityEdit() {
        if (coreTeaching) {
            throw ApiException.of(HttpStatus.CONFLICT, "COURSE_IDENTITY_LOCKED",
                    "课程代码和名称创建后不能修改。请保留原课程和已有教学记录。");
        }
    }
}
