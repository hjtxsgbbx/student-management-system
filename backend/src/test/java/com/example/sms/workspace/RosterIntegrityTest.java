package com.example.sms.workspace;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class RosterIntegrityTest extends ApiTestSupport {
    private static final String COURSES = "/api/teacher/courses";
    private static final String CLASSES = "/api/classes";
    private static final String MEMBERS = COURSES + "/crs_04/members";
    private static final String SHEET = COURSES + "/crs_01/scoresheets/grp_01a";
    private String teacher;

    @BeforeEach
    void authenticate() throws Exception {
        teacher = teacherToken();
    }

    @Test
    void invalidSingleAndBulkAddsLeaveTheCourseEmpty() throws Exception {
        for (String key : List.of("studentId", "classId")) {
            String path = key.equals("studentId") ? MEMBERS : MEMBERS + "/bulk";
            expect(400, postReq(path, teacher, "{}"));
            expect(400, postReq(path, teacher, om.writeValueAsString(Map.of(key, "  "))));
            expect(404, postReq(path, teacher, om.writeValueAsString(Map.of(key, "unknown"))));
        }
        jdbc.update("UPDATE student SET class_id=NULL WHERE student_id='stu_0101'");
        expect(400, postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0101\"}"));
        var empty = ok(getReq(MEMBERS, teacher));
        assertThat(empty.path("memberTotal").asInt(-1)).isZero();
        assertThat(empty.path("groups")).isEmpty();
    }

    @Test
    void batchRetriesSkipExistingStudentsAndKeepOneSheet() throws Exception {
        String bulk = MEMBERS + "/bulk";
        var initial = ok(postReq(bulk, teacher, "{\"classId\":\" cls_01 \",\"dryRun\":true}"));
        String body = "{\"classId\":\" cls_01 \",\"preview\":" + initial.get("preview") + "}";
        assertThat(ok(postReq(bulk, teacher, body)).path("added").asInt()).isEqualTo(6);
        var preview = ok(postReq(bulk, teacher, "{\"classId\":\"cls_01\",\"dryRun\":true}"));
        assertThat(preview.at("/sample/0/action").asText()).isEqualTo("SKIP_ALREADY_MEMBER");
        assertThat(preview.path("toAdd").asInt(-1)).isZero();
        var repeated = ok(postReq(bulk, teacher, body));
        assertThat(repeated.path("added").asInt(-1)).isZero();
        assertThat(repeated.path("skipped").asInt()).isEqualTo(6);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM scoresheet WHERE course_id='crs_04'", Integer.class)).isOne();
    }

    @Test
    void lockedGroupsRejectManualBulkAndPreviewChanges() throws Exception {
        String path = COURSES + "/crs_03/members";
        for (var request : List.of(postReq(path, teacher, "{\"studentId\":\"stu_0102\"}"),
                postReq(path + "/bulk", teacher, "{\"classId\":\"cls_01\",\"dryRun\":true}"),
                postReq(path + "/bulk", teacher, "{\"classId\":\"cls_01\"}"))) {
            assertThat(expect(409, request).path("error").asText()).isEqualTo("SHEET_LOCKED");
        }
        assertThat(ok(getReq(path, teacher)).path("memberTotal").asInt()).isEqualTo(3);
    }

    @Test
    void removingTheLastStudentRetiresTheGroupAndSheetTogether() throws Exception {
        String id = ok(postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0102\"}")).path("groupId").asText();
        String sheet = COURSES + "/crs_04/scoresheets/" + id;
        assertThat(ok(getReq(sheet, teacher)).path("total").asInt()).isOne();
        ok(deleteReq(MEMBERS + "/stu_0102", teacher));
        expect(404, getReq(sheet, teacher));
        expect(404, getReq(COURSES + "/crs_04/scoresheets/grp_01a", teacher));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM scoresheet WHERE group_id=?", Integer.class, id)).isZero();
        assertThat(ok(getReq(MEMBERS, teacher)).path("groups")).isEmpty();
    }

    @Test
    void draftRejectsUnknownStudentMissingVersionAndExcessPrecisionWithoutPartialSave() throws Exception {
        String rows = """
                {"scores":[{"studentId":"stu_0101","score":70},{"studentId":"missing","score":80}]}
                """;
        assertThat(expect(409, putReq(SHEET, teacher, rows)).path("error").asText()).isEqualTo("STALE_VERSION");
        String current = rows.replace("{\"scores\"", "{\"version\":6,\"scores\"");
        for (String body : List.of(current, current.replace("missing", "stu_0102").replace("80", "80.01"))) {
            assertThat(expect(400, putReq(SHEET, teacher, body)).path("error").asText()).isEqualTo("INVALID_SCORE");
        }
        var sheet = ok(getReq(SHEET, teacher));
        assertThat(sheet.path("version").asInt()).isEqualTo(6);
        assertThat(sheet.at("/scores/0/studentId").asText()).isEqualTo("stu_0101");
        assertThat(sheet.at("/scores/0/score").asText("")).isEmpty();
    }

    @Test
    void directoryAndSheetClampPaginationAndDistinguishBlankFromUnmatchedSearch() throws Exception {
        for (String path : List.of(CLASSES + "/cls_01/students", SHEET)) {
            var defaults = ok(getReq(path + "?page=-1&pageSize=0&q=  ", teacher));
            assertThat(defaults.path("page").asInt()).isOne();
            assertThat(defaults.path("pageSize").asInt()).isEqualTo(path.equals(SHEET) ? 4 : 5);
            assertThat(defaults.has("query")).isFalse();
            var missing = ok(getReq(path + "?page=2147483647&pageSize=2147483647&q=  unknown  ", teacher));
            assertThat(missing.path("page").asInt()).isOne();
            assertThat(missing.path("pageSize").asInt()).isEqualTo(100);
            assertThat(missing.path("query").asText()).isEqualTo("unknown");
            assertThat(missing.path("total").asInt(-1)).isZero();
            assertThat(missing.path("matchedOf").asInt()).isEqualTo(defaults.path("total").asInt());
        }
    }

    @Test
    void renameIsIdempotentButCannotReuseAnotherClassNameOrRemoveReferencedClasses() throws Exception {
        String path = CLASSES + "/cls_01";
        String same = "{\"name\":\" 2026计算机应用1班 \"}";
        assertThat(ok(patchReq(path, teacher, same)).path("classId").asText()).isEqualTo("cls_01");
        expect(409, patchReq(path, teacher, same.replace("1班", "2班")));
        expect(404, deleteReq(CLASSES + "/missing", teacher));
        jdbc.update("UPDATE student SET class_id='cls_02' WHERE class_id='cls_01'");
        var relation = expect(409, deleteReq(path, teacher)).path("relation");
        assertThat(relation.path("studentCount").asInt(-1)).isZero();
        assertThat(relation.path("historyCourseGroupRefs").asInt()).isPositive();
        assertThat(relation.path("hasScoreSheet").asBoolean()).isTrue();
    }

    @Test
    void staleSequencesRecoverWithoutOverwritingExistingClassOrCourse() throws Exception {
        jdbc.update("UPDATE id_seq SET next_val=3 WHERE seq_name='class'");
        jdbc.update("UPDATE id_seq SET next_val=4 WHERE seq_name='course'");
        assertThat(expect(201, postReq(CLASSES, teacher, "{\"name\":\"新班级\"}")).path("classId").asText())
                .isEqualTo("cls_05");
        String course = "{\"name\":\"新课程\",\"code\":\"NEW-001\"}";
        assertThat(expect(201, postReq(COURSES, teacher, course)).path("courseId").asText()).isEqualTo("crs_06");
        assertThat(jdbc.queryForObject("SELECT code FROM course WHERE course_id='crs_05'", String.class)).isEqualTo("PY-301");
        assertThat(ok(getReq(COURSES + "?q=  ", teacher)).path("items").size()).isEqualTo(5);
        expect(400, postReq(COURSES, teacher, course.replace("新课程", "新".repeat(101)).replace("001", "002")));
        expect(404, deleteReq(COURSES + "/missing", teacher));
    }
}
