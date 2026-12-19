package com.example.sms.workspace.dto;

import com.example.sms.common.ApiException;
import com.example.sms.domain.Course;
import com.example.sms.domain.MemberRow;
import com.example.sms.domain.SchoolClass;
import com.example.sms.domain.Student;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;

/** Optimistic concurrency markers for the entire ordered roster, including rows outside the sample. */
public record MemberPreview(String courseVersion, String rosterVersion, String additionsVersion) {
    public static String courseVersion(Course course) {
        var fields = new StringBuilder();
        append(fields, course.getCourseId(), course.getOwnerTeacherId(), course.getCode(), course.getName(),
                String.valueOf(course.getOfferingRevision()));
        return digest(fields);
    }

    public static MemberPreview of(String version, SchoolClass group, List<Student> students, List<Student> additions,
                                   Map<String, MemberRow> seats) {
        var roster = new StringBuilder();
        append(roster, group.getClassId(), group.getName());
        for (var student : students) append(roster, student.getStudentId(), student.getSno(), student.getName());
        var plan = new StringBuilder();
        for (var student : additions) append(plan, student.getStudentId());
        for (var student : students) {
            String id = student.getStudentId();
            append(plan, id, seats.get(id).getRosterVersion());
        }
        return new MemberPreview(version, digest(roster), digest(plan));
    }

    public static void verifyCourse(String current, String expected) {
        if (!current.equals(expected)) throw ApiException.of(HttpStatus.CONFLICT, "OFFERING_CHANGED",
                "课程信息已更新，本次没有加入学生。请刷新课程并重新核对。");
    }

    public void verify(MemberPreview reviewed, boolean allJoined) {
        verifyCourse(courseVersion, reviewed.courseVersion);
        // A retry after the entire class joined has no side effects. Partial changes still need a new review.
        if (!rosterVersion.equals(reviewed.rosterVersion) || reviewed.additionsVersion == null
                || (!allJoined && !additionsVersion.equals(reviewed.additionsVersion))) {
            throw ApiException.of(HttpStatus.CONFLICT, "ROSTER_CHANGED",
                    "班级或待加入名单已变化，本次没有加入学生。请重新预览并核对。");
        }
    }

    private static void append(StringBuilder fields, String... values) {
        for (String value : values) {
            if (value == null) fields.append("-1:");
            else fields.append(value.length()).append(':').append(value);
        }
    }

    private static String digest(StringBuilder fields) {
        try {
            var sha = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(sha.digest(fields.toString().getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
