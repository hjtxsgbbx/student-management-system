package com.example.sms.results;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class ResultsApiTest extends ApiTestSupport {
    private static final String API = "/api/results";
    private static final String PROPOSAL = """
            {"sheetId":"sh_03a","studentId":"stu_0101","version":5,"kind":"CORRECTION","score":82,"reason":"漏计实验成绩"}
            """;
    private static final String APPROVE = """
            {"approve":true,"decision":"已核对原始记录"}
            """;
    private static final String DRAFT = """
            {"version":2,"weights":{"practice":40,"routine":0,"exam":60},"rows":[
            {"studentId":"stu_0101","examState":"REGULAR","practice":80,"exam":90},
            {"studentId":"stu_0102","examState":"ABSENT"},
            {"studentId":"stu_0103","examState":"DEFERRED"},
            {"studentId":"stu_0104","examState":"REGULAR","practice":0,"exam":0}]}
            """;
    private static final String CONFIRM = "/api/teacher/courses/crs_02/scoresheets/grp_02a/confirm";

    @Test void componentSaveReportsCurrentCountsWhenAbsenceIsAddedOrRemoved() throws Exception {
        String teacher = teacherToken();
        String absent = DRAFT.replace("\"examState\":\"ABSENT\"", "\"examState\":\"ABSENT\",\"practice\":80,\"exam\":null");
        String missing = absent.replace("ABSENT", "REGULAR");
        int version = 2;
        for (String draft : java.util.List.of(missing, absent, missing)) {
            var saved = ok(putReq(API + "/weights/sh_02a", teacher,
                    draft.replace("\"version\":2", "\"version\":" + version++)));
            var current = ok(getReq("/api/teacher/courses?q=WEB-101", teacher)).at("/items/0/stats");
            assertThat(current.get("notRecorded").asInt()).isEqualTo(draft.equals(missing) ? 1 : 0);
            assertThat(saved.get("courseStats")).isEqualTo(current);
        }
    }

    @Test void mismatchedCourseCannotDropHiddenStudentComponentsWhenTheVisibleRowsAreSaved() throws Exception {
        assertStoredComponentsSurvive("UPDATE course_member SET course_id='crs_04' WHERE course_id='crs_02' AND student_id='stu_0104'");
    }

    @Test void deletedMembershipCannotMakeSavedComponentsDisappearOnTheNextSave() throws Exception {
        assertStoredComponentsSurvive("DELETE FROM course_member WHERE course_id='crs_02' AND student_id='stu_0104'");
    }

    private void assertStoredComponentsSurvive(String brokenRoster) throws Exception {
        String teacher = teacherToken(), path = API + "/weights/sh_02a";
        ok(putReq(path, teacher, DRAFT));
        jdbc.update(brokenRoster);
        String marks = "SELECT * FROM result_component WHERE scoresheet_id='sh_02a' ORDER BY student_id";
        var before = jdbc.queryForList(marks);
        assertThat(before).hasSize(4);
        int events = jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class);
        var draft = (com.fasterxml.jackson.databind.node.ObjectNode) om.readTree(DRAFT);
        draft.put("version", 3);
        var rows = (com.fasterxml.jackson.databind.node.ArrayNode) draft.get("rows");
        rows.remove(3);
        ((com.fasterxml.jackson.databind.node.ObjectNode) rows.get(0)).put("practice", 65);
        var denial = expect(409, putReq(path, teacher, draft.toString()));
        assertThat(denial.path("error").asText()).isEqualTo("ROSTER_INCOMPLETE");
        assertThat(jdbc.queryForList(marks)).isEqualTo(before);
        assertThat(score("sh_02a", "stu_0101")).isEqualByComparingTo("86");
        assertThat(jdbc.queryForObject("SELECT revision FROM result_scheme WHERE scoresheet_id='sh_02a'", Integer.class))
                .isEqualTo(3);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isEqualTo(events);
        assertThat(expect(409, postReq(CONFIRM + "?version=3", teacher, "{}")).path("error").asText())
                .isEqualTo("ROSTER_INCOMPLETE");
    }

    @Test void missingRequiredMarkOrBlankTextCannotEraseAnExistingOrdinaryTotal() throws Exception {
        String teacher = teacherToken(), path = API + "/weights/sh_02a";
        var original = score("sh_02a", "stu_0104");
        assertThat(original).isNotNull();
        for (String replacement : java.util.List.of("", ",\"exam\":\" \"", ",\"exam\":\"null\"")) {
            expect(400, putReq(path, teacher, DRAFT.replace(",\"exam\":0", replacement)));
            assertThat(score("sh_02a", "stu_0104")).isEqualByComparingTo(original);
        }
        ok(putReq(path, teacher, DRAFT));
    }

    @Test void omittedSavedComponentsRejectTheWholeDraftIncludingZeroAndZeroWeight() throws Exception {
        String teacher = teacherToken(), path = API + "/weights/sh_02a";
        String full = DRAFT.replace("\"practice\":80", "\"practice\":80,\"routine\":77");
        ok(putReq(path, teacher, full));
        var before = ok(getReq(API + "/weights", teacher));
        int events = jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class);
        String update = full.replace("\"version\":2", "\"version\":3").replace(":80,", ":85,");
        for (String omitted : java.util.List.of(",\"exam\":90", ",\"practice\":85", ",\"routine\":77", ",\"exam\":0")) {
            var error = expect(400, putReq(path, teacher, update.replace(omitted, "")));
            assertThat(error.at("/fieldErrors/0/field").asText()).contains(omitted.split("\"")[1]);
            assertThat(ok(getReq(API + "/weights", teacher))).isEqualTo(before);
            assertThat(score("sh_02a", "stu_0101")).isEqualByComparingTo("86");
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isEqualTo(events);
        }
        ok(putReq(path, teacher, update.replace("\"exam\":90", "\"exam\":null")));
        assertThat(score("sh_02a", "stu_0101")).isNull();
        assertThat(score("sh_02a", "stu_0104")).isEqualByComparingTo("0");
    }

    @Test void changeRequiresACurrentVersionAndAnApplicableReason() throws Exception {
        String teacher = teacherToken();
        String path = API + "/changes";
        expect(400, postReq(path, teacher, PROPOSAL.replace(":82", ":null")));
        for (String invalid : java.util.List.of(PROPOSAL.replace(":5,", ":null,"), PROPOSAL.replace(":5,", ":4,"),
                PROPOSAL.replace("\"CORRECTION\"", "null"), PROPOSAL.replace("CORRECTION", "UNKNOWN"),
                PROPOSAL.replace(":82", ":42"), PROPOSAL.replace("0101", "0105").replace("CORRECTION", "MAKEUP"))) {
            expect(409, postReq(path, teacher, invalid));
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM result_change WHERE scoresheet_id='sh_03a'", Integer.class))
                .isZero();
        assertThat(ok(postReq(path, teacher, PROPOSAL.replace("CORRECTION", "MAKEUP"))).path("id").asText()).isNotBlank();
    }

    @Test void aDeferredExamAllowsMakeupButNotCorrectionOrReviewOfANumericGrade() throws Exception {
        String teacher = teacherToken();
        ok(putReq(API + "/weights/sh_02a", teacher, DRAFT));
        ok(postReq(CONFIRM + "?version=3", teacher, "{}"));
        String target = PROPOSAL.replace("03a", "02a").replace("0101", "0103").replace(":5,", ":4,");
        expect(409, postReq(API + "/reviews", login("s2026010103"), """
                {"sheetId":"sh_02a","studentId":"stu_0103","version":4,"question":"请核对原分"}
                """));
        expect(409, postReq(API + "/changes", teacher, target));
        assertThat(ok(postReq(API + "/changes", teacher, target.replace("CORRECTION", "MAKEUP")))
                .path("id").asText()).isNotEmpty();
    }

    @Test void changedSourceGradeRequiresRejectionAndNeverAppliesAStaleApproval() throws Exception {
        String admin = login("admin01");
        String id = ok(postReq(API + "/changes", teacherToken(), PROPOSAL)).path("id").asText();
        String path = API + "/changes/" + id + "/decision";
        expect(400, postReq(path, admin, "{}"));
        jdbc.update("UPDATE score SET score=48 WHERE scoresheet_id='sh_03a' AND student_id='stu_0101'");
        expect(409, postReq(path, admin, APPROVE));
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("48");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event WHERE request_id=?", Integer.class, id))
                .isZero();
        assertThat(ok(postReq(path, admin, APPROVE.replace("true", "false"))).path("status").asText()).isEqualTo("REJECTED");
    }

    private BigDecimal score(String sheet, String student) {
        return jdbc.queryForObject("SELECT score FROM score WHERE scoresheet_id=? AND student_id=?",
                BigDecimal.class, sheet, student);
    }

    @Test void reviewRequiresOwnPublishedResultAndAssignedInstructorAndNeverChangesGrade() throws Exception {
        String student = studentToken(), teacher = teacherToken(), other = teacher2Token();
        String question = """
                {"sheetId":"sh_03a","version":5,"question":"请核对实验成绩"}
                """;
        expect(403, postReq(API + "/reviews", teacher, question));
        expect(403, postReq(API + "/reviews", student, question.replace("{", "{\"studentId\":\"stu_0105\",")));
        expect(404, postReq(API + "/reviews", student, question.replace("sh_03a", "sh_02a")));
        String id = ok(postReq(API + "/reviews", student, question)).path("id").asText();
        expect(409, postReq(API + "/reviews", student, question));
        String path = API + "/reviews/" + id + "/reply";
        String reply = "{\"reply\":\"已核对，另行报教务审批\"}";
        expect(403, postReq(path, other, reply));
        assertThat(ok(getReq(API + "/records", other)).toString()).doesNotContain("请核对实验成绩");
        ok(postReq(path, teacher, reply));
        expect(409, postReq(path, teacher, reply));
        assertThat(ok(getReq(API + "/records", student)).toString())
                .contains("另行报教务审批").doesNotContain("stu_0105", "sh_02a");
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("42");
        ok(postReq(API + "/reviews", student, question));
    }

    @Test void changeKeepsSubmittedAndRejectedValuesOutOfPublishedResultsAndPreservesHistory() throws Exception {
        String student = studentToken(), teacher = teacherToken(), admin = login("admin01");
        String path = API + "/changes";
        expect(403, postReq(path, teacher2Token(), PROPOSAL));
        expect(409, postReq(path, teacher, PROPOSAL.replace("CORRECTION", "SUPPLEMENT")));
        String id = ok(postReq(path, teacher, PROPOSAL)).path("id").asText();
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("42");
        assertThat(ok(getReq(API + "/records", student)).path("changes")).isEmpty();
        expect(409, postReq(path, teacher, PROPOSAL));
        expect(403, postReq(path + "/" + id + "/decision", teacher, APPROVE));
        ok(postReq(path + "/" + id + "/decision", admin, APPROVE.replace("true", "false")));
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("42");
        id = ok(postReq(path, teacher, PROPOSAL)).path("id").asText();
        approveCurrent(id, admin);
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("82");
        assertThat(score("sh_03a", "stu_0105")).isEqualByComparingTo("90.5");
        assertThat(jdbc.queryForObject("SELECT status FROM scoresheet WHERE scoresheet_id='sh_03a'", String.class))
                .isEqualTo("CONFIRMED");
        String transcript = API + "/transcript/term_autumn";
        assertThat(ok(getReq(transcript + "/1", student)).path("courses").get(0).path("score").asInt()).isEqualTo(42);
        assertThat(ok(getReq(transcript + "/2", student)).path("courses").get(0).path("score").asInt()).isEqualTo(82);
        assertThat(ok(postReq(transcript, student, "{}")).path("revision").asInt()).isEqualTo(2);
        expect(404, getReq(transcript + "/1", login("s2026010105")));
        expect(403, getReq(API + "/transcript", admin));
        assertThat(ok(getReq(API + "/transcript", student)).path("progress").path("earned").asDouble()).isEqualTo(3.0);
        expect(409, postReq(path + "/" + id + "/decision", admin, APPROVE));
    }

    private void approveCurrent(String id, String admin) throws Exception {
        String path = API + "/changes/" + id;
        JsonNode preview = ok(getReq(path + "/impact", admin));
        ok(postReq(path + "/decision", admin, APPROVE.replace("{", "{\"preview\":" + preview + ",")));
    }

    @Test void omittingThePreviewCannotApproveAStaleRequest() throws Exception {
        String teacher = teacherToken(), admin = login("admin01"), student = studentToken();
        String changes = API + "/changes";
        String first = ok(postReq(changes, teacher, PROPOSAL)).path("id").asText();
        String second = ok(postReq(changes, teacher, PROPOSAL.replace("0101", "0105")
                .replace("\"score\":82", "\"score\":91"))).path("id").asText();
        String path = changes + "/" + first;
        String endpoint = path + "/decision";
        JsonNode old = ok(getReq(path + "/impact", admin));
        assertThat(old.path("version").asInt()).isEqualTo(5);
        approveCurrent(second, admin);
        JsonNode current = ok(getReq(path + "/impact", admin));
        assertThat(current.path("version").asInt()).isEqualTo(6);
        for (String body : new String[]{APPROVE.replace("{", "{\"preview\":" + old + ","),
                APPROVE, APPROVE.replace("{", "{\"preview\":null,")}) {
            JsonNode error = expect(409, postReq(endpoint, admin, body));
            assertThat(error.path("error").asText()).isEqualTo("RESULT_CONFLICT");
            assertThat(error.path("message").asText()).contains("预览");
            assertThat(ok(getReq(path + "/impact", admin))).isEqualTo(current);
            assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("42");
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM result_transcript WHERE student_id='stu_0101'",
                    Integer.class)).isZero();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event WHERE request_id=?",
                    Integer.class, first)).isZero();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key IN (?,?)",
                    Integer.class, "approved:" + first, "decision:" + first)).isZero();
        }
        approveCurrent(first, admin);
        assertThat(ok(getReq(API + "/transcript/term_autumn/2", student)).at("/courses/0/score").asInt()).isEqualTo(82);
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'",
                Integer.class)).isEqualTo(7);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key IN (?,?)",
                Integer.class, "approved:" + first, "decision:" + first)).isEqualTo(2);
    }

    @Test void impactIsReadOnlyScopedAndRejectsAStaleApproval() throws Exception {
        String teacher = teacherToken(), admin = login("admin01"), student = studentToken();
        String id = ok(postReq(API + "/changes", teacher, PROPOSAL)).path("id").asText();
        String path = API + "/changes/" + id;
        expect(403, getReq(path + "/impact", teacher));
        expect(403, getReq(path + "/impact", student));
        JsonNode preview = ok(getReq(path + "/impact", admin));
        assertThat(preview.path("version").asInt()).isEqualTo(5);
        assertThat(preview.at("/before/earned").decimalValue()).isEqualByComparingTo("0");
        assertThat(preview.at("/after/earned").decimalValue()).isEqualByComparingTo("3");
        assertThat(preview.at("/after/points").decimalValue()).isEqualByComparingTo("3.2");
        assertThat(preview.toString()).doesNotContain("stu_", "subjects", "sno");
        assertThat(ok(getReq(API + "/transcript", student)).path("versions")).isEmpty();
        String approval = APPROVE.replace("{", "{\"preview\":" + preview + ",");
        jdbc.update("UPDATE scoresheet SET version=version+1 WHERE scoresheet_id='sh_03a'");
        expect(409, postReq(path + "/decision", admin, approval));
        assertThat(score("sh_03a", "stu_0101")).isEqualByComparingTo("42");
        JsonNode fresh = ok(getReq(path + "/impact", admin));
        ok(postReq(path + "/decision", admin, APPROVE.replace("{", "{\"preview\":" + fresh + ",")));
        expect(409, getReq(path + "/impact", admin));
        JsonNode progress = ok(getReq(API + "/transcript", student)).get("progress");
        assertThat(progress.path("earned").decimalValue()).isEqualByComparingTo(fresh.at("/after/earned").decimalValue());
    }

    private JsonNode webProgress(String token) throws Exception {
        for (var item : ok(getReq(API + "/transcript", token)).at("/progress/subjects")) {
            if ("WEB-101".equals(item.path("code").asText())) return item;
        }
        throw new AssertionError("WEB-101 missing");
    }

    @Test void anotherTermsPassChangesPreviewEvenWhenTheOriginalSheetVersionIsUnchanged() throws Exception {
        String teacher = teacherToken(), admin = login("admin01"), student = studentToken();
        String id = ok(postReq(API + "/changes", teacher, PROPOSAL)).path("id").asText();
        String path = API + "/changes/" + id;
        JsonNode stale = ok(getReq(path + "/impact", admin));
        jdbc.update("INSERT INTO campus_term VALUES('next_term','下一学期','2027-02-01','2027-05-01')");
        jdbc.update("UPDATE campus_offering SET subject_code='DB-201',term_id='next_term' WHERE course_id='crs_02'");
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE scoresheet_id='sh_02a'");
        jdbc.update("UPDATE score SET score=90 WHERE scoresheet_id='sh_02a' AND student_id='stu_0101'");
        expect(409, postReq(path + "/decision", admin, APPROVE.replace("{", "{\"preview\":" + stale + ",")));
        JsonNode current = ok(getReq(path + "/impact", admin));
        assertThat(current.path("version")).isEqualTo(stale.path("version"));
        assertThat(current.get("before")).isEqualTo(current.get("after"));
        assertThat(current.at("/after/score").asInt()).isEqualTo(90);
        ok(postReq(path + "/decision", admin, APPROVE.replace("{", "{\"preview\":" + current + ",")));
        JsonNode actual = ok(getReq(API + "/transcript", student)).get("progress");
        assertThat(actual.get("earned").asInt()).isEqualTo(3);
        assertThat(actual.get("gpa").asDouble()).isEqualTo(4);
    }

    @Test void progressSeparatesPendingFromPublishedExamStatesAndApprovedAttempts() throws Exception {
        String teacher = teacherToken(), absent = login("s2026010102"), deferred = login("s2026010103");
        ok(putReq(API + "/weights/sh_02a", teacher, DRAFT));
        assertThat(webProgress(absent).path("status").asText()).isEqualTo("PENDING");
        assertThat(webProgress(deferred).toString()).doesNotContain("DEFERRED");
        ok(postReq(CONFIRM + "?version=3", teacher, "{}"));
        assertThat(webProgress(absent).path("status").asText()).isEqualTo("ABSENT");
        assertThat(webProgress(absent).path("earned").asInt(-1)).isZero();
        assertThat(webProgress(deferred).path("status").asText()).isEqualTo("DEFERRED");
        assertThat(webProgress(deferred).path("score").isNull()).isTrue();
        assertThat(webProgress(login("s2026010104")).path("status").asText()).isEqualTo("FAILED");
        String makeup = """
                {"sheetId":"sh_02a","studentId":"stu_0102","version":4,"kind":"MAKEUP","score":77,"reason":"补考"}
                """;
        String id = ok(postReq(API + "/changes", teacher, makeup)).path("id").asText();
        assertThat(webProgress(absent).path("status").asText()).isEqualTo("ABSENT");
        approveCurrent(id, login("admin01"));
        assertThat(webProgress(absent).path("status").asText()).isEqualTo("PASSED");
        assertThat(webProgress(absent).path("earned").asInt(-1)).isEqualTo(3);
        assertThat(webProgress(absent).path("score").asInt()).isEqualTo(77);
        assertThat(webProgress(deferred).path("status").asText()).isEqualTo("DEFERRED");
    }

    @Test void weightedSheetsRejectIncompleteMarksAndPreserveAbsenceDeferralAndZero() throws Exception {
        String teacher = teacherToken(), student = studentToken();
        String path = API + "/weights/sh_02a";
        expect(403, putReq(path, student, DRAFT));
        expect(403, putReq(path, teacher2Token(), DRAFT));
        expect(400, putReq(path, teacher, DRAFT.replace(":40,", ":50,")));
        expect(400, putReq(path, teacher, DRAFT.replace(":40,", ":40.7,")));
        ok(putReq(path, teacher, DRAFT.replace("\"exam\":90", "\"exam\":null")));
        assertThat(score("sh_02a", "stu_0101")).isNull();
        String sheet = "/api/teacher/courses/crs_02/scoresheets/grp_02a";
        assertThat(ok(getReq(sheet, teacher)).get("componentMode").asBoolean()).isTrue();
        expect(409, putReq(sheet, teacher, """
                {"version":3,"scores":[{"studentId":"stu_0102","score":55}]}
                """));
        expect(409, deleteReq("/api/teacher/courses/crs_02/members/stu_0102", teacher));
        assertThat(ok(getReq("/api/student/courses?status=ABSENT", login("s2026010102"))).path("items")).isEmpty();
        expect(409, postReq(CONFIRM + "?version=3", teacher, "{}"));
        expect(409, putReq(path, teacher, DRAFT));
        ok(putReq(path, teacher, DRAFT.replace("\"version\":2", "\"version\":3")));
        assertThat(score("sh_02a", "stu_0101")).isEqualByComparingTo("86");
        assertThat(score("sh_02a", "stu_0102")).isNull();
        assertThat(score("sh_02a", "stu_0103")).isNull();
        assertThat(score("sh_02a", "stu_0104")).isEqualByComparingTo("0");
        assertThat(ok(getReq(API + "/weights", student)).toString()).doesNotContain("sh_02a", "stu_0102");
        ok(postReq(CONFIRM + "?version=4", teacher, "{}"));
        JsonNode published = ok(getReq(sheet, teacher)).get("scores");
        assertThat(published.at("/1/examState").asText()).isEqualTo("ABSENT");
        assertThat(published.at("/2/examState").asText()).isEqualTo("DEFERRED");
        assertThat(published.at("/3/score").decimalValue()).isEqualByComparingTo("0");
        JsonNode course = ok(getReq("/api/teacher/courses?q=WEB-101", teacher)).at("/items/0/stats");
        assertThat(course.get("notRecorded").asInt()).isZero();
        assertThat(course.get("failed").asInt()).isEqualTo(1);
        JsonNode groups = ok(getReq("/api/teacher/gradebook", teacher)).get("groups");
        JsonNode group = java.util.stream.StreamSupport.stream(groups.spliterator(), false)
                .filter(g -> "grp_02a".equals(g.path("groupId").asText())).findFirst().orElseThrow();
        assertThat(group.get("recorded").asInt()).isEqualTo(4);
        assertThat(group.get("below60").asInt()).isOne();
        assertThat(group.get("points").decimalValue()).isEqualByComparingTo("86");
        var csv = getReq(sheet + "/export", teacher).andReturn().getResponse()
                .getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        assertThat(csv.lines().count()).isEqualTo(5);
        assertThat(csv).contains(",,缺考", ",,缓考", ",0.0,不及格", ",86.0,及格");
        expect(409, putReq(path, teacher, DRAFT));
        assertThat(ok(getReq(API + "/weights", student)).toString()).contains("sh_02a", "practice", "86");
        String absent = login("s2026010102");
        assertThat(ok(getReq(API + "/transcript", absent)).toString()).contains("ABSENT");
        JsonNode absentCourses = ok(getReq("/api/student/courses?status=ABSENT", absent)).path("items");
        assertThat(absentCourses).hasSize(1);
        assertThat(absentCourses.get(0).path("publishStatus").asText()).isEqualTo("PUBLISHED");
        assertThat(absentCourses.get(0).path("passStatus").isNull()).isTrue();
        assertThat(absentCourses.get(0).path("score").isNull()).isTrue();
        assertThat(ok(getReq("/api/student/courses?status=UNPUBLISHED", absent)).toString()).doesNotContain("crs_02");
        assertThat(ok(getReq("/api/student/courses?status=DEFERRED", login("s2026010103"))).toString())
                .contains("缓考", "crs_02");
        String makeup = """
                {"sheetId":"sh_02a","studentId":"stu_0102","version":5,"kind":"MAKEUP","score":72,"reason":"参加补考"}
                """;
        expect(409, postReq(API + "/changes", teacher, makeup.replace("MAKEUP", "SUPPLEMENT")));
        String id = ok(postReq(API + "/changes", teacher, makeup)).path("id").asText();
        approveCurrent(id, login("admin01"));
        JsonNode line = ok(getReq(API + "/transcript", absent)).path("terms").get(0).path("courses").get(0);
        assertThat(line.path("attempts").asInt()).isEqualTo(2);
        assertThat(line.path("state").asText()).isEqualTo("MAKEUP");
        assertThat(line.path("score").asInt()).isEqualTo(72);
        JsonNode updated = ok(getReq(sheet, teacher)).at("/scores/1");
        assertThat(updated.path("examState").isTextual()).isFalse();
        assertThat(updated.get("score").asInt()).isEqualTo(72);
        assertThat(ok(getReq("/api/student/courses?status=ABSENT", absent)).path("items")).isEmpty();
        assertThat(ok(getReq("/api/student/courses?status=PASSED", absent)).toString()).contains("crs_02");
    }

    @Test void supplementInsertsPreviouslyMissingRowAndMaintainsDistinctCourseCredits() throws Exception {
        String teacher = teacherToken(), admin = login("admin01");
        jdbc.update("""
                INSERT INTO course_member(course_id,student_id,group_id,joined_class_id,joined_class_name,joined_at)
                VALUES('crs_03','stu_0102','grp_03a','cls_01','一班',CURRENT_TIMESTAMP)
                """);
        String supplement = PROPOSAL.replace("stu_0101", "stu_0102").replace("CORRECTION", "SUPPLEMENT");
        String id = ok(postReq(API + "/changes", teacher, supplement)).path("id").asText();
        approveCurrent(id, admin);
        assertThat(score("sh_03a", "stu_0102")).isEqualByComparingTo("82");
        jdbc.update("INSERT INTO campus_term VALUES('test_spring','春季测试','2027-02-01','2027-05-01')");
        jdbc.update("UPDATE campus_offering SET subject_code='DB-201',term_id='test_spring' WHERE course_id='crs_02'");
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE scoresheet_id='sh_02a'");
        jdbc.update("UPDATE score SET score=90 WHERE scoresheet_id='sh_02a' AND student_id='stu_0102'");
        JsonNode progress = ok(getReq(API + "/transcript", login("s2026010102"))).path("progress");
        assertThat(progress.path("earned").asDouble()).isEqualTo(3);
        assertThat(progress.path("gpa").asDouble()).isEqualTo(4);
    }

    @Test void requiredCoursesRemainVisibleToStudentsWhoHaveNotEnrolled() throws Exception {
        String admin = login("admin01"), student = studentToken();
        String path = API + "/curriculum";
        String body = "{\"classId\":\"cls_01\",\"courseId\":\"crs_02\"}";
        jdbc.update("DELETE FROM result_required WHERE class_id='cls_01' AND subject_code='WEB-101'");
        expect(403, postReq(path, student, body));
        ok(postReq(path, admin, body));
        expect(409, postReq(path, admin, body));
        JsonNode progress = ok(getReq(API + "/transcript", login("s2026010105"))).path("progress");
        assertThat(progress.toString()).contains("WEB-101", "NOT_ENROLLED");
        ok(postReq(path + "/remove", admin, "{\"classId\":\"cls_01\",\"code\":\"WEB-101\"}"));
    }
}
