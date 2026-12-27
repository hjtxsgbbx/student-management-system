package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class CourseBatchTest extends ApiTestSupport {
    @Test void supplementaryCourseTitlesMatchAcrossOfficeAndBothBatchEntrypoints() throws Exception {
        String teacher = teacherToken(), admin = login("admin01"), term = term(admin);
        String full = "课".repeat(98) + "𠮷末";
        String single = """
                {"teacherId":"t_01","termId":"%s","code":"Q-001","name":"　%s　","capacity":30,"credits":3}
                """.formatted(term,full);
        expect(400, postReq("/api/campus/offerings",admin,single.replace("末","末超")));
        expect(400, postReq("/api/campus/offerings",admin,single.replace(full,"\u200b")));
        ok(postReq("/api/campus/offerings",admin,single));
        for (boolean office : new boolean[]{false,true}) {
            String api = office ? OFFICE_BATCH : TEACHER_BATCH;
            String token = office ? admin : teacher;
            String batch = office
                    ? "{\"termId\":\""+term+"\",\"teacherId\":\"t_01\",\"rows\":[{\"code\":\"Q-002\",\"name\":\""+full+"\",\"credits\":3,\"capacity\":30}]}"
                    : "{\"rows\":[{\"code\":\"Q-003\",\"name\":\""+full+"\"}]}";
            String bad = batch.replace("末","末超");
            assertThat(ok(postReq(api+"/preview",token,bad)).path("errorCount").asInt()).isOne();
            expect(400,postReq(api,token,bad));
            String invisible = batch.replace(full,"\u2060\u200b");
            assertThat(ok(postReq(api+"/preview",token,invisible)).path("errorCount").asInt()).isOne();
            expect(400, postReq(api,token,invisible));
            assertThat(ok(postReq(api+"/preview",token,batch)).path("errorCount").asInt()).isZero();
            ok(postReq(api,token,batch));
        }
        assertThat(count("SELECT COUNT(*) FROM course WHERE code LIKE 'Q-00%' AND name=?",full)).isEqualTo(3);
    }

    private static final String TEACHER_BATCH = "/api/teacher/courses/batch";
    private static final String OFFICE_BATCH = "/api/campus/offerings/batch";
    private static final String SHEET = "/api/teacher/courses/crs_01/scoresheets/grp_01a";

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    private String term(String admin) throws Exception {
        return ok(postReq("/api/campus/terms", admin, """
                {"title":"批量开课学期","start":"2030-02-01","end":"2030-07-01"}
                """)).get("termId").asText();
    }

    @Test void batchPreviewAndCommitUseTheSameNameBoundaries() throws Exception {
        String teacher = teacherToken();
        String body = """
                {"rows":[{"code":"SP-1","name":"\u00a0Math\u3000"},{"code":"SP-2","name":"\u00a0"}]}
                """;
        var preview = ok(postReq(TEACHER_BATCH + "/preview", teacher, body));
        assertThat(preview.path("errorCount").asInt()).isOne();
        assertThat(preview.path("rows").path(0).path("name").asText()).isEqualTo("Math");
        expect(400, postReq(TEACHER_BATCH, teacher, body));
        assertThat(count("SELECT COUNT(*) FROM course WHERE code LIKE 'SP-%'")).isZero();
        ok(postReq(TEACHER_BATCH, teacher, body.replace("\u00a0\"", "物理\u00a0\"")));
        assertThat(count("SELECT COUNT(*) FROM course WHERE code='SP-1' AND name='Math'")).isOne();
        assertThat(count("SELECT COUNT(*) FROM course WHERE code='SP-2' AND name='物理'")).isOne();
    }

    @Test void teacherPreviewReportsEveryBadRowAndNeverWrites() throws Exception {
        String teacher = teacherToken();
        String body = """
                {"rows":[{"code":"NU-1","name":"课程一"},{"code":"NU-1","name":"课程二"},
                         {"code":"DB-201","name":"已占用"},{"code":"a","name":"  "},null,
                         {"code":"NU-2","name":"课程三"}]}
                """;
        var result = ok(postReq(TEACHER_BATCH + "/preview", teacher, body));
        assertThat(result.path("errorCount").asInt()).isEqualTo(5);
        var rows = result.path("rows");
        assertThat(rows).hasSize(6);
        assertThat(rows.path(0).path("errors").toString()).contains("重复");
        assertThat(rows.path(1).path("errors").toString()).contains("重复");
        assertThat(rows.path(2).path("errors").toString()).contains("使用");
        assertThat(rows.path(3).path("errors")).hasSize(2);
        assertThat(rows.path(4).path("row").asInt()).isEqualTo(5);
        assertThat(rows.path(5).path("errors")).isEmpty();
        var rejected = expect(400, postReq(TEACHER_BATCH, teacher, body));
        assertThat(rejected.path("rows")).isEqualTo(rows);
        assertThat(rejected.path("partialSave").asBoolean(true)).isFalse();
        assertThat(count("SELECT COUNT(*) FROM course WHERE code LIKE 'NU-%'")).isZero();
    }

    @Test void validTeacherBatchIsOwnedUnassignedAndRecheckedAgainstNewConflicts() throws Exception {
        String teacher = teacherToken();
        String body = """
                {"rows":[{"code":" NU-1 ","name":"课程一"},{"code":"NU-2","name":"课程二"}]}
                """;
        assertThat(ok(postReq(TEACHER_BATCH + "/preview", teacher, body)).path("errorCount").asInt()).isZero();
        assertThat(count("SELECT COUNT(*) FROM course WHERE code LIKE 'NU-%'")).isZero();
        expect(201, postReq("/api/teacher/courses", teacher2Token(), """
                {"code":"NU-2","name":"另一位老师已创建"}
                """));
        expect(400, postReq(TEACHER_BATCH, teacher, body));
        assertThat(count("SELECT COUNT(*) FROM course WHERE code='NU-1'")).isZero();
        var result = ok(postReq(TEACHER_BATCH, teacher, body.replace("NU-2", "NU-3")));
        assertThat(result.path("courseIds")).hasSize(2);
        assertThat(count("""
                SELECT COUNT(*) FROM course c LEFT JOIN campus_offering o ON o.course_id=c.course_id
                WHERE c.code IN ('NU-1','NU-3') AND c.owner_teacher_id='t_01' AND o.course_id IS NULL
                """)).isEqualTo(2);
    }

    @Test void batchRolesAndAssignmentFieldsCannotBeBypassed() throws Exception {
        String teacher = teacherToken(), student = studentToken(), admin = login("admin01");
        String request = """
                {"rows":[{"code":"NEW-1","name":"测试"}]}
                """;
        for (String suffix : new String[]{"/preview", ""}) {
            expect(403, postReq(TEACHER_BATCH + suffix, student, request));
            expect(403, postReq(TEACHER_BATCH + suffix, admin, request));
            expect(403, postReq(OFFICE_BATCH + suffix, teacher, request));
            expect(403, postReq(OFFICE_BATCH + suffix, student, request));
            expect(403, postReq(TEACHER_BATCH + suffix, teacher,
                    request.replace("\"rows\"", "\"teacherId\":\"t_02\",\"rows\"")));
            expect(403, postReq(TEACHER_BATCH + suffix, teacher, """
                    {"rows":[{"sourceId":"crs_05","revision":0}]}
                    """));
        }
        expect(403, getReq(OFFICE_BATCH + "/sources?termId=term_autumn", teacher));
        expect(400, postReq(TEACHER_BATCH, teacher, "{\"rows\":[]}"));
        String overLimit = "{\"rows\":[" + "null,".repeat(100) + "null]}";
        expect(400, postReq(TEACHER_BATCH, teacher, overLimit));
        assertThat(count("SELECT COUNT(*) FROM course WHERE code='NEW-1'")).isZero();
    }

    @Test void officeRejectsBadSeatsDecimalsSectionsAndDatesBeforeAnyNoticeOrWrite() throws Exception {
        String admin = login("admin01");
        String request = """
                {"termId":"term_autumn","teacherId":"t_01","rows":[
                    {"code":"NEW-1","name":"开课甲","credits":"3.5","capacity":"20"},
                    {"code":"NEW-2","name":"开课乙","credits":"3.55","capacity":1.5},
                    {"code":"NEW-3","name":"开课丙","credits":"a","capacity":5001},
                    {"code":"JAVA2026A","name":"JavaWeb 应用开发","credits":4,"capacity":40},
                    {"sourceId":"crs_02","revision":0}]}
                """;
        var result = ok(postReq(OFFICE_BATCH + "/preview", admin, request));
        assertThat(result.path("errorCount").asInt()).isEqualTo(4);
        assertThat(result.at("/rows/1/errors")).hasSize(2);
        assertThat(result.at("/rows/2/errors")).hasSize(2);
        assertThat(result.at("/rows/3/errors").toString()).contains("同一教师");
        assertThat(result.at("/rows/4/errors").toString()).contains("其他学期");
        expect(400, postReq(OFFICE_BATCH, admin, request));
        var dates = ok(postReq(OFFICE_BATCH + "/preview", admin,
                request.replace("\"rows\"", "\"addClosesOn\":\"2030-01-01\",\"rows\"")));
        assertThat(dates.at("/rows/0/errors").toString()).contains("截止日");
        assertThat(count("SELECT COUNT(*) FROM course WHERE code LIKE 'NEW-%'")).isZero();
        assertThat(count("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'assignment-%'")).isZero();
    }

    @Test void crossTermCopyUsesNewIdsAndOnlyBasicInfoEvenForConfirmedSheets() throws Exception {
        String admin = login("admin01"), term = term(admin);
        String source = OFFICE_BATCH + "/sources?termId=term_autumn&size=1&page=1";
        var page = ok(getReq(source, admin));
        assertThat(page.at("/window/total").asInt()).isEqualTo(3);
        assertThat(page.at("/items/0/courseId").asText()).isEqualTo("crs_03");
        assertThat(page.at("/items/0").has("members")).isFalse();
        String request = """
                {"teacherId":"t_02","termId":"%s","rows":[{"sourceId":"crs_01","revision":0},
                 {"sourceId":"crs_03","revision":0},{"code":"NEW-2","name":"批量新开","credits":3,"capacity":20}]}
                """.formatted(term);
        var review = ok(postReq(OFFICE_BATCH + "/preview", admin, request));
        assertThat(review.at("/rows/0/code").asText()).isEqualTo("JAVA2026A");
        assertThat(review.at("/rows/0/credits").asInt()).isEqualTo(4);
        assertThat(review.at("/rows/0/capacity").asInt()).isEqualTo(80);
        jdbc.update("UPDATE campus_offering SET revision=1,capacity=81 WHERE course_id='crs_03'");
        var stale = expect(400, postReq(OFFICE_BATCH, admin, request));
        assertThat(stale.at("/rows/1/errors").toString()).contains("重新选择");
        assertThat(count("SELECT COUNT(*) FROM campus_offering WHERE term_id=?", term)).isZero();
        String current = request.replace("\"crs_03\",\"revision\":0", "\"crs_03\",\"revision\":1");
        var ids = ok(postReq(OFFICE_BATCH, admin, current)).path("courseIds");
        assertThat(ids).hasSize(3);
        for (var id : ids) {
            assertThat(id.asText()).isNotIn("crs_01", "crs_03");
            assertThat(count("""
                    SELECT COUNT(*) FROM campus_offering o JOIN course c ON o.course_id=c.course_id
                    WHERE o.course_id=? AND o.term_id=? AND c.owner_teacher_id='t_02' AND o.revision=0
                    """, id.asText(), term)).isOne();
            for (String table : new String[]{"course_member","course_group","scoresheet","campus_session","campus_waitlist"})
                assertThat(count("SELECT COUNT(*) FROM " + table + " WHERE course_id=?", id.asText())).isZero();
        }
        assertThat(count("SELECT COUNT(*) FROM course_member WHERE course_id='crs_01'")).isEqualTo(8);
        assertThat(count("SELECT COUNT(*) FROM scoresheet WHERE course_id='crs_03' AND status='CONFIRMED'")).isOne();
        assertThat(count("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'assignment-%'")).isEqualTo(3);
        assertThat(count("SELECT COUNT(*) FROM campus_log WHERE action_name='安排开课'")).isEqualTo(3);
    }

    @Test void scoresIdentifyEachStudentAndReasonWithoutWritingValidRows() throws Exception {
        String teacher = teacherToken();
        String request = """
                {"version":6,"scores":[{"studentId":"stu_0101","score":76},
                 {"studentId":"stu_0102","score":-2},{"studentId":"stu_0103","score":100.1},
                 {"studentId":"stu_0104","score":79.55},{"studentId":"stu_0101","score":80}]}
                """;
        var before = ok(getReq(SHEET, teacher));
        var errors = expect(400, putReq(SHEET, teacher, request)).path("fieldErrors");
        assertThat(errors).hasSize(4);
        assertThat(errors.at("/0/row").asInt()).isEqualTo(2);
        assertThat(errors.at("/0/sno").asText()).isEqualTo("2026010102");
        assertThat(errors.at("/0/name").asText()).isEqualTo("李静");
        assertThat(errors.at("/0/reason").asText()).contains("低于 0");
        assertThat(errors.at("/1/reason").asText()).contains("超过 100");
        assertThat(errors.at("/2/reason").asText()).contains("一位小数");
        assertThat(errors.at("/3/reason").asText()).contains("重复");
        assertThat(ok(getReq(SHEET, teacher))).isEqualTo(before);
    }
}
