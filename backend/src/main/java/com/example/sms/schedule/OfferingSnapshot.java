package com.example.sms.schedule;

import com.example.sms.common.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;

/** Compare only after taking the course or campus write lock. Never reinterpret an old ID after an edit. */
public record OfferingSnapshot(Integer expectedRevision, String expectedCode, String expectedTeacherId) {
    public void verify(JdbcTemplate db, String id, boolean checkTeacher) {
        db.query("""
                SELECT o.revision,o.subject_code,c.owner_teacher_id
                FROM campus_offering o JOIN course c ON c.course_id=o.course_id WHERE o.course_id=?
                """, (rs, i) -> {
            verify(rs.getInt(1), rs.getString(2), rs.getString(3), checkTeacher);
            return true;
        }, id).stream().findFirst().orElseThrow(EnrollmentGuard::noOffering);
    }

    void verify(int actual, String code, String teacher, boolean checkTeacher) {
        boolean legacy = expectedRevision == null && expectedCode == null && expectedTeacherId == null;
        boolean valid = legacy ? actual == 0 : expectedRevision != null && expectedRevision == actual
                && code.equals(expectedCode) && (!checkTeacher || teacher.equals(expectedTeacherId));
        if (!valid) throw ApiException.of(HttpStatus.CONFLICT, "OFFERING_CHANGED",
                "开课内容或授课教师已更新，本次没有提交。请刷新并核对课程后重新选择。");
    }
}
