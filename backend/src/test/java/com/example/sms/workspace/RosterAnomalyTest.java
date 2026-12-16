package com.example.sms.workspace;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;

/** Old imports can leave directory references and scores that the current API would reject. */
class RosterAnomalyTest extends ApiTestSupport {
    private static final String MEMBERS = "/api/teacher/courses/crs_04/members";
    private static final String SHEET = "/api/teacher/courses/crs_01/scoresheets/grp_01a";

    @Test void anOrphanGroupCannotHideAnUngradedStudentEvenWhenNoScoreRowExists() throws Exception {
        String teacher = teacherToken();
        jdbc.update("DELETE FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'");
        jdbc.update("UPDATE course_member SET group_id='missing' WHERE course_id='crs_01' AND student_id='stu_0101'");
        assertRosterBlocked(teacher);
        var draft = ok(getReq(SHEET + "?filter=failed", teacher));
        assertThat(draft.path("classTotal").asInt()).isEqualTo(4);
        assertThat(draft.path("classRecorded").asInt()).isEqualTo(3);
        assertThat(draft.path("rosterIssue").asText()).isNotBlank();
        jdbc.update("UPDATE course_member SET group_id='grp_01a' WHERE course_id='crs_01' AND student_id='stu_0101'");
        // A real transfer after enrollment must not move the historical grade.
        jdbc.update("UPDATE student SET class_id='cls_02' WHERE student_id='stu_0101'");
        assertThat(expect(409, postReq(SHEET + "/confirm?version=6", teacher, "{}")).path("error").asText())
                .isEqualTo("INCOMPLETE_SHEET");
        ok(putReq(SHEET, teacher, """
                {"version":6,"scores":[{"studentId":"stu_0101","score":0}]}
                """));
        ok(postReq(SHEET + "/confirm?version=7", teacher, "{}"));
    }

    @Test void swappingTwoMembersAcrossGroupsWithEqualHeadcountsBlocksBothSheets() throws Exception {
        String teacher = teacherToken();
        jdbc.update("""
                UPDATE course_member SET group_id=CASE student_id WHEN 'stu_0101' THEN 'grp_01b' ELSE 'grp_01a' END
                WHERE course_id='crs_01' AND student_id IN ('stu_0101','stu_0201')
                """);
        assertRosterBlocked(teacher);
        var other = SHEET.replace("01a", "01b");
        assertThat(expect(409, postReq(other + "/confirm?version=3", teacher, "{}")).path("error").asText())
                .isEqualTo("ROSTER_INCOMPLETE");
        assertThat(ok(getReq(SHEET, teacher)).path("scores").toString()).doesNotContain("stu_0201");
        assertThat(ok(getReq(other, teacher)).path("scores").toString()).doesNotContain("stu_0101");
    }

    @Test void missingGroupCannotBeBypassedByRemovingTheMember() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE course_member SET group_id='missing' WHERE course_id='crs_01' AND student_id='stu_0102'");
        var denied = expect(409, deleteReq("/api/teacher/courses/crs_01/members/stu_0102", teacher));
        assertThat(denied.path("error").asText()).isEqualTo("ROSTER_INCOMPLETE");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id='crs_01' AND student_id='stu_0102'",
                Integer.class)).isOne();
    }

    @Test void missingStudentProfileDoesNotAllowRemovalOfAnExistingGrade() throws Exception {
        String teacher = teacherToken();
        jdbc.update("DELETE FROM student WHERE student_id='stu_0104'");
        expect(409, deleteReq("/api/teacher/courses/crs_01/members/stu_0104", teacher));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id='crs_01' AND student_id='stu_0104'",
                Integer.class)).isOne();
    }

    @Test void sheetAssignedToAnotherCourseIsUnavailableForReadingWritingAndPublication() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE scoresheet SET course_id='crs_04' WHERE scoresheet_id='sh_01a'");
        expect(404, getReq(SHEET, teacher));
        expect(404, putReq(SHEET, teacher, """
                {"version":6,"scores":[{"studentId":"stu_0101","score":75}]}
                """));
        expect(404, postReq(SHEET + "/confirm?version=6", teacher, "{}"));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
    }

    @Test void missingProfileBlocksPublicationUntilTheMemberAndScoreAreRestored() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE student SET student_id='temporarily-missing' WHERE student_id='stu_0101'");
        assertRosterBlocked(teacher);
        var draft = ok(getReq(SHEET, teacher));
        assertThat(draft.path("classTotal").asInt()).isEqualTo(4);
        assertThat(draft.path("classRecorded").asInt()).isEqualTo(3);
        assertThat(draft.path("rosterIssue").asText()).isNotBlank();

        jdbc.update("UPDATE student SET student_id='stu_0101' WHERE student_id='temporarily-missing'");
        assertThat(expect(409, postReq(SHEET + "/confirm?version=6", teacher, "{}")).path("error").asText())
                .isEqualTo("INCOMPLETE_SHEET");
        ok(putReq(SHEET, teacher, """
                {"version":6,"scores":[{"studentId":"stu_0101","score":75}]}
                """));
        ok(postReq(SHEET + "/confirm?version=7", teacher, "{}"));
        expect(409, postReq(SHEET + "/confirm?version=7", teacher, "{}"));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_01a'",
                Integer.class)).isEqualTo(4);
    }

    @Test void anEmptyOrEntirelyUnresolvableRosterCannotBeConfirmed() throws Exception {
        String teacher = teacherToken();
        jdbc.update("DELETE FROM student WHERE student_id IN (SELECT student_id FROM course_member WHERE group_id='grp_01a')");
        assertRosterBlocked(teacher);
        jdbc.update("DELETE FROM course_member WHERE group_id='grp_01a'");
        assertRosterBlocked(teacher);
    }

    @Test void aMemberOfAnotherCourseCannotCountTowardsPublication() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE course_member SET course_id='crs_04' WHERE group_id='grp_01a' AND student_id='stu_0101'");
        assertRosterBlocked(teacher);
    }

    private void assertRosterBlocked(String teacher) throws Exception {
        var before = jdbc.queryForList("SELECT * FROM score WHERE scoresheet_id='sh_01a' ORDER BY student_id");
        var denied = expect(409, postReq(SHEET + "/confirm?version=6", teacher, "{}"));
        assertThat(denied.path("error").asText()).isEqualTo("ROSTER_INCOMPLETE");
        assertThat(jdbc.queryForList("SELECT * FROM score WHERE scoresheet_id='sh_01a' ORDER BY student_id"))
                .isEqualTo(before);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM scoresheet WHERE scoresheet_id='sh_01a' AND status='DRAFT' AND version=6",
                Integer.class)).isOne();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_01a'",
                Integer.class)).isZero();
    }

    @Test void staleClassReferenceDoesNotCreateAnOrphanGroup() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE student SET class_id='missing-class' WHERE student_id='stu_0101'");
        var result = expect(400, postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0101\"}"));
        assertThat(result.at("/fieldErrors/0/field").asText()).isEqualTo("studentId");
        assertThat(result.at("/fieldErrors/0/reason").asText()).contains("班级已被删除");
        assertThat(ok(getReq(MEMBERS, teacher)).path("members")).isEmpty();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_group WHERE course_id='crs_04'", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM scoresheet WHERE course_id='crs_04'", Integer.class)).isZero();
    }

    @Test void existingGroupWithMissingSheetDoesNotExposeOrChangeHistoricalScores() throws Exception {
        String teacher = teacherToken();
        jdbc.update("DELETE FROM scoresheet WHERE scoresheet_id='sh_01a'");
        var before = jdbc.queryForList("SELECT * FROM score WHERE scoresheet_id='sh_01a' ORDER BY student_id");
        assertThat(before).hasSize(4);
        expect(404, getReq(SHEET, teacher));
        expect(404, putReq(SHEET, teacher, """
                {"version":6,"scores":[{"studentId":"stu_0101","score":70}]}
                """));
        expect(404, postReq(SHEET + "/confirm?version=6", teacher, "{}"));
        assertThat(jdbc.queryForList("SELECT * FROM score WHERE scoresheet_id='sh_01a' ORDER BY student_id"))
                .isEqualTo(before);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
    }

    @Test void outOfRangeHistoricalScoresAndMissingMarksAreReportedTogetherWithoutPublishing() throws Exception {
        String teacher = teacherToken();
        jdbc.update("UPDATE score SET score=-0.1 WHERE scoresheet_id='sh_01a' AND student_id='stu_0103'");
        jdbc.update("UPDATE score SET score=100.1 WHERE scoresheet_id='sh_01a' AND student_id='stu_0104'");
        var before = ok(getReq(SHEET, teacher));
        var denied = expect(409, postReq(SHEET + "/confirm?version=6", teacher, "{}"));
        assertThat(denied.path("error").asText()).isEqualTo("INCOMPLETE_SHEET");
        assertThat(denied.path("notRecorded")).hasSize(1);
        assertThat(denied.at("/notRecorded/0/studentId").asText()).isEqualTo("stu_0101");
        assertThat(denied.path("invalid")).hasSize(2);
        assertThat(denied.at("/invalid/0/position").asInt()).isEqualTo(3);
        assertThat(denied.at("/invalid/0/reason").asText()).contains("低于");
        assertThat(denied.at("/invalid/1/position").asInt()).isEqualTo(4);
        assertThat(denied.at("/invalid/1/reason").asText()).contains("超过");
        assertThat(ok(getReq(SHEET, teacher))).isEqualTo(before);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key='published-sh_01a'",
                Integer.class)).isZero();
    }
}
