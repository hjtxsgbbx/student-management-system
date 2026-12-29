package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.Test;
import org.springframework.test.context.TestPropertySource;

import static org.assertj.core.api.Assertions.assertThat;

@TestPropertySource(properties = {"app.core-teaching=true",
        "spring.datasource.url=jdbc:h2:mem:core_teaching;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"})
class CoreTeachingTest extends ApiTestSupport {
    @Test void publishedClassCannotBeChangedThroughCorrectionOrAnotherExam() throws Exception {
        String teacher = teacherToken();
        for (String kind : java.util.List.of("CORRECTION", "MAKEUP", "RETAKE")) {
            String proposal = """
                    {"sheetId":"sh_03a","studentId":"stu_0101","version":5,
                     "kind":"%s","score":82,"reason":"复核课堂实验成绩"}
                    """.formatted(kind);
            var error = expect(409, postReq("/api/results/changes", teacher, proposal));
            assertThat(error.path("error").asText()).isEqualTo("SHEET_LOCKED");
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM result_change WHERE scoresheet_id='sh_03a'",
                Integer.class)).isZero();
    }

    @Test void switchingToClassroomModeProtectsAlreadyPendingApprovals() throws Exception {
        // A pending request may predate the switch from extended to classroom mode.
        jdbc.update("""
                INSERT INTO result_change(change_id,scoresheet_id,student_id,kind,original_score,
                    proposed_score,reason,requested_by,requested_at,status,open_slot)
                VALUES('before-switch','sh_03a','stu_0101','CORRECTION',42,82,'漏计实验成绩',
                       't_01',CURRENT_TIMESTAMP,'PENDING',1)
                """);
        String admin = login("admin01"), path = "/api/results/changes/before-switch";
        var decision = om.createObjectNode().put("approve", true).put("decision", "核对完成");
        decision.set("preview", ok(getReq(path + "/impact", admin)));
        var error = expect(409, postReq(path + "/decision", admin, decision.toString()));
        assertThat(error.path("error").asText()).isEqualTo("SHEET_LOCKED");
        assertThat(jdbc.queryForObject("SELECT status FROM result_change WHERE change_id='before-switch'",
                String.class)).isEqualTo("PENDING");
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_03a'",
                Integer.class)).isEqualTo(5);
        assertThat(jdbc.queryForObject("SELECT score FROM score WHERE scoresheet_id='sh_03a' AND student_id='stu_0101'",
                java.math.BigDecimal.class)).isEqualByComparingTo("42");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event WHERE request_id='before-switch'",
                Integer.class)).isZero();
        decision.put("approve", false);
        assertThat(ok(postReq(path + "/decision", admin, decision.toString())).path("status").asText())
                .isEqualTo("REJECTED");
    }

    private String classroomTerm(String admin) throws Exception {
        return ok(postReq("/api/campus/terms", admin, """
                {"title":"课堂代码核验","start":"2000-01-01","end":"2199-12-31"}
                """)).get("termId").asText();
    }

    @Test void classroomOfficeCannotReuseAnUnassignedCodeButCanArchiveItsOwner() throws Exception {
        String admin = login("admin01"), teacher = teacherToken(), term = classroomTerm(admin);
        var saved = expect(201, postReq("/api/teacher/courses", teacher,
                "{\"code\":\"LAB-905\",\"name\":\"数学基础\"}"));
        String path = "/api/campus/offerings";
        String create = """
                {"teacherId":"t_02","code":"LAB-905","name":"生命科学","termId":"%s","capacity":40,"credits":3}
                """.formatted(term);
        assertThat(expect(409, postReq(path, admin, create)).path("error").asText())
                .isEqualTo("COURSE_CODE_IN_USE");
        String id = saved.path("courseId").asText();
        var archive = ((ObjectNode) om.readTree(create)).put("teacherId","t_01")
                .put("name","数学基础").put("existingId",id);
        assertThat(ok(postReq(path, admin, archive.toString())).path("courseId").asText()).isEqualTo(id);
        expect(409, postReq(path, admin, create.replace("生命科学","数学基础")));
        var read = ok(getReq("/api/teacher/courses?q=LAB-905", teacher)).path("items");
        assertThat(read).hasSize(1);
        assertThat(read.get(0).path("name").asText()).isEqualTo("数学基础");
        assertThat(jdbc.queryForObject("SELECT count(*) FROM campus_offering WHERE subject_code='LAB-905'", Integer.class)).isOne();
    }

    @Test void previewDoesNotReserveAClassroomCodeAndFailedCommitCreatesNothing() throws Exception {
        String admin = login("admin01"), term = classroomTerm(admin);
        String path = "/api/campus/offerings/batch";
        String batch = """
                {"teacherId":"t_02","termId":"%s","rows":[
                 {"code":"CL-901","name":"物理","capacity":30,"credits":3},
                 {"code":"CL-902","name":"生物","capacity":30,"credits":3}]}
                """.formatted(term);
        assertThat(ok(postReq(path + "/preview", admin, batch)).path("errorCount").asInt()).isZero();
        expect(201, postReq("/api/teacher/courses", teacherToken(), "{\"code\":\"CL-902\",\"name\":\"化学\"}"));
        var preview = ok(postReq(path + "/preview", admin, batch));
        assertThat(preview.path("errorCount").asInt()).isOne();
        assertThat(preview.at("/rows/1/errors/0").asText()).contains("课程代码");
        expect(400, postReq(path, admin, batch));
        assertThat(jdbc.queryForObject("SELECT count(*) FROM course WHERE code LIKE 'CL-90%'",Integer.class)).isOne();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM campus_offering WHERE subject_code LIKE 'CL-90%'",Integer.class)).isZero();
    }

    @Test void malformedScorePointsAtTheRosterMemberWithoutSavingAnyOtherRows() throws Exception {
        String teacher = teacherToken();
        String path = "/api/teacher/courses/crs_01/scoresheets/grp_01b";
        var before = ok(getReq(path, teacher));
        var request = om.createObjectNode().put("version", before.path("version").asInt());
        var scores = request.putArray("scores");
        for (var row : before.path("scores")) {
            scores.addObject().put("studentId", row.path("studentId").asText()).set("score", row.get("score"));
        }
        ((ObjectNode) scores.get(0)).put("score", 0);
        var second = (ObjectNode) scores.get(1);
        for (String raw : new String[]{"\"错分\"", "\"\"", "\"  \"", "\"null\"", "true", "[]", "{}", "101", "88.12"}) {
            second.set("score", om.readTree(raw));
            var error = expect(400, putReq(path, teacher, request.toString()));
            assertThat(error.path("error").asText()).isEqualTo("INVALID_SCORE");
            assertThat(error.has("partialSave") && !error.path("partialSave").asBoolean()).isTrue();
            var bad = error.at("/fieldErrors/0");
            assertThat(bad.path("row").asInt()).isEqualTo(2);
            assertThat(bad.path("studentId").asText()).isEqualTo("stu_0202");
            assertThat(bad.path("sno").asText()).isEqualTo("2026010202");
            assertThat(bad.path("name").asText()).isEqualTo("周航");
            assertThat(bad.path("reason").asText()).isNotBlank();
            assertThat(ok(getReq(path, teacher))).isEqualTo(before);
        }
        second.putNull("score");
        ok(putReq(path, teacher, request.toString()));
        var saved = ok(getReq(path, teacher));
        assertThat(saved.path("version").asInt()).isEqualTo(before.path("version").asInt()+1);
        assertThat(saved.at("/scores/0/score").decimalValue()).isZero();
        assertThat(saved.at("/scores/1/score").isNull()).isTrue();
    }

    @Test void unexpectedChangesOutsideTheTeachersSelectionRejectTheWholeWrite() throws Exception {
        String teacher = teacherToken();
        String path = "/api/teacher/courses/crs_01/scoresheets/grp_01b";
        var before = ok(getReq(path, teacher));
        var request = om.createObjectNode().put("version", before.path("version").asInt());
        var scores = request.putArray("scores");
        for (var row : before.path("scores")) {
            scores.addObject().put("studentId", row.path("studentId").asText()).set("score", row.get("score"));
        }
        String first = scores.at("/0/studentId").asText();
        var selected = request.putArray("editedStudentIds").add(first);
        ((ObjectNode) scores.get(0)).put("score", 0);
        ((ObjectNode) scores.get(2)).putNull("score");
        assertThat(expect(409, putReq(path, teacher, request.toString())).path("error").asText())
                .isEqualTo("UNEXPECTED_SCORE_CHANGE");
        ((ObjectNode) scores.get(2)).put("score", 88);
        for (String invalid : new String[]{first, null, "unknown"}) {
            selected.add(invalid);
            assertThat(expect(400, putReq(path, teacher, request.toString())).path("error").asText())
                    .isEqualTo("INVALID_EDIT_SELECTION");
            selected.remove(1);
        }
        selected.removeAll();
        expect(400, putReq(path, teacher, request.toString()));
        assertThat(ok(getReq(path, teacher))).isEqualTo(before);
        selected.add(first);
        ok(putReq(path, teacher, request.toString()));
        var after = ok(getReq(path, teacher));
        assertThat(after.path("version").asInt()).isEqualTo(before.path("version").asInt() + 1);
        assertThat(after.at("/scores/0/score").asDouble(-1)).isZero();
        assertThat(after.at("/scores/2/score").asDouble()).isEqualTo(88.0);
    }

    @Test void replacingWholeSheetKeepsTimestampsOfUnchangedMarksAndAuditMatchesTheEdit() throws Exception {
        String teacher = teacherToken();
        String path = "/api/teacher/courses/crs_01/scoresheets/grp_01b";
        var before = ok(getReq(path, teacher));
        int version = before.path("version").asInt();
        var request = om.createObjectNode().put("version", version);
        var scores = request.putArray("scores");
        for (var row : before.path("scores")) {
            scores.addObject().put("studentId", row.path("studentId").asText()).set("score", row.get("score"));
        }
        assertThat(scores).hasSize(4);
        assertThat(scores.at("/0/score").isNull()).isTrue();
        assertThat(scores.at("/2/score").asDouble()).isEqualTo(88.0);
        ((ObjectNode) scores.get(1)).put("score", 0);
        ((ObjectNode) scores.get(2)).put("score", 88);
        String rows = "SELECT student_id, score, updated_at FROM score WHERE scoresheet_id='sh_01b' ORDER BY student_id";
        String audits = "SELECT student_id FROM grade_audit_event WHERE scoresheet_id='sh_01b' "
                + "AND action='SCORE_CHANGED' AND from_version>=?";
        var original = jdbc.queryForList(rows);
        var result = ok(putReq(path, teacher, request.toString()));
        assertThat(result.path("version").asInt()).isEqualTo(version + 1);
        assertThat(result.path("savedDraftCount").asInt()).isEqualTo(4);
        var changed = jdbc.queryForList(rows);
        assertThat(changed).hasSize(4);
        assertThat(changed.get(1).get("updated_at")).isNotEqualTo(original.get(1).get("updated_at"));
        assertThat(ok(getReq(path, teacher)).at("/scores/1/score").asDouble(-1)).isZero();
        assertThat(jdbc.queryForList(audits, String.class, version)).containsExactly("stu_0202");
        for (int index : new int[]{0, 2, 3}) {
            assertThat(changed.get(index)).isEqualTo(original.get(index));
        }
        // Even an identical resubmission must pass the sheet lock and the version check.
        expect(409, putReq(path, teacher, request.toString()));
        request.put("version", version + 1);
        var repeated = ok(putReq(path, teacher, request.toString()));
        assertThat(repeated.path("version").asInt()).isEqualTo(version + 2);
        assertThat(jdbc.queryForList(rows)).isEqualTo(changed);
        assertThat(jdbc.queryForList(audits, String.class, version)).containsExactly("stu_0202");
    }

    @Test void wholeClassWritesRejectPartialInvalidAndStalePayloadsWithoutChangingOtherRows() throws Exception {
        String token = teacherToken();
        String path = "/api/teacher/courses/crs_01/scoresheets/grp_01b";
        var before = ok(getReq(path + "?pageSize=100", token));
        var rows = om.createArrayNode();
        for (var row : before.path("scores")) {
            rows.addObject().put("studentId", row.path("studentId").asText()).set("score", row.get("score"));
        }
        assertThat(rows.size()).isGreaterThan(1);
        var request = om.createObjectNode().put("version", before.path("version").asInt());
        var partial = rows.deepCopy();
        partial.remove(0);
        request.set("scores", partial);
        assertThat(expect(400, putReq(path, token, request.toString())).path("error").asText())
                .isEqualTo("INCOMPLETE_SHEET");
        request.set("scores", rows);
        ObjectNode first = (ObjectNode) rows.get(0);
        ObjectNode second = (ObjectNode) rows.get(1);
        first.put("score", 0);
        second.put("score", 101);
        assertThat(expect(400, putReq(path, token, request.toString())).path("error").asText())
                .isEqualTo("INVALID_SCORE");
        assertThat(ok(getReq(path + "?pageSize=100", token))).isEqualTo(before);
        second.putNull("score");
        var saved = ok(putReq(path, token, request.toString()));
        assertThat(saved.path("version").asInt()).isEqualTo(before.path("version").asInt() + 1);
        assertThat(saved.path("savedDraftCount").asInt()).isEqualTo(rows.size());
        first.put("score", 99);
        var conflict = expect(409, putReq(path, token, request.toString()));
        assertThat(conflict.path("error").asText()).isEqualTo("STALE_VERSION");
        assertThat(conflict.path("latestValues")).hasSize(rows.size());
        var after = ok(getReq(path + "?pageSize=100", token));
        assertThat(after.at("/scores/0/score").asInt(-1)).isZero();
        assertThat(after.at("/scores/1/score").isNull()).isTrue();
    }

    @Test void combinedStudentReadKeepsProfileAndPublicationRules() throws Exception {
        String path = "/api/student/courses?includeProfile=true";
        String student = studentToken();
        var result = ok(getReq(path, student));
        assertThat(result.path("profile")).isEqualTo(ok(getReq("/api/student/me", student)));
        assertThat(result.path("studentId")).isEqualTo(result.at("/profile/studentId"));
        assertThat(result.path("items")).isEqualTo(ok(getReq("/api/student/courses", student)).path("items"));
        assertThat(ok(getReq("/api/me", student)).path("navigation")).hasSize(1);
        expect(403, getReq(path, teacherToken()));
        expect(403, getReq(path, login("admin01")));
    }

    @Test void teacherCannotRenameEvenAnEmptyCourseAndOwnershipStillApplies() throws Exception {
        String teacher = teacherToken();
        assertThat(ok(getReq("/api/me", teacher)).path("coreTeaching").asBoolean()).isTrue();
        String path = "/api/teacher/courses/crs_04";
        String edit = """
                {"expectedCode":"PY-101","expectedName":"Python 程序设计","code":"PY-102","name":"Python 基础"}
                """;
        expect(403, putReq(path, teacher2Token(), edit));
        for (String request : new String[]{edit, edit.replace("PY-102", "PY-101"),
                edit.replace("Python 基础", "Python 程序设计")}) {
            assertThat(expect(409, putReq(path, teacher, request)).path("error").asText())
                    .isEqualTo("COURSE_IDENTITY_LOCKED");
        }
        var rows = ok(getReq("/api/teacher/courses?q=PY-101", teacher)).path("items");
        assertThat(rows).hasSize(1);
        assertThat(rows.get(0).path("name").asText()).isEqualTo("Python 程序设计");
    }

    @Test void officeCannotRenameOrPartiallyApplyCapacityButMayEditCapacityAlone() throws Exception {
        String admin = login("admin01");
        String term = ok(postReq("/api/campus/terms", admin, """
                {"title":"基础教学学期","start":"2000-01-01","end":"2199-12-31"}
                """)).get("termId").asText();
        String id = ok(postReq("/api/campus/offerings", admin, """
                {"teacherId":"t_01","code":"M-710","name":"高等数学","termId":"%s","capacity":40,"credits":3}
                """.formatted(term))).get("courseId").asText();
        String path = "/api/campus/offerings/" + id;
        String edit = """
                {"expectedTeacherId":"t_01","revision":0,"code":"M-710","name":"高等数学","capacity":48}
                """;
        for (String request : new String[]{edit.replace("M-710", "M-711"), edit.replace("高等数学", "大学数学")}) {
            assertThat(expect(409, putReq(path, admin, request)).path("error").asText())
                    .isEqualTo("COURSE_IDENTITY_LOCKED");
        }
        assertThat(jdbc.queryForObject("SELECT capacity FROM campus_offering WHERE course_id=?", Integer.class, id))
                .isEqualTo(40);
        assertThat(ok(putReq(path, admin, edit)).path("revision").asInt()).isEqualTo(1);
        expect(409, putReq(path, admin, edit));
    }

    // The same four-student group is exercised under the extended policy in ResultsApiTest.
    private String mixedMarks(int version, String exam, String absent, String deferred) {
        return """
                {"version":%d,"weights":{"practice":40,"routine":0,"exam":60},"rows":[
                {"studentId":"stu_0101","examState":"REGULAR","practice":80,"exam":%s},
                {"studentId":"stu_0102",%s},
                {"studentId":"stu_0103",%s},
                {"studentId":"stu_0104","examState":"REGULAR","practice":0,"exam":0}]}
                """.formatted(version, exam, absent, deferred);
    }

    private static final String ABSENCE = "\"examState\":\"ABSENT\"";
    private static final String DEFERRAL = "\"examState\":\"DEFERRED\"";
    private static final String GRADED = "\"examState\":\"REGULAR\",\"practice\":80,\"exam\":90";
    private static final String COMPONENTS = "/api/results/weights/sh_02a";
    private static final String WEB_SHEET = "/api/teacher/courses/crs_02/scoresheets/grp_02a";

    @Test void classroomCountsAllNullsAndKeepsAnExplicitZeroInTheFailingBand() throws Exception {
        String teacher = teacherToken();
        var saved = ok(putReq(COMPONENTS, teacher, mixedMarks(2, "null", ABSENCE, DEFERRAL)));
        var stats = ok(getReq("/api/teacher/courses?q=WEB-101", teacher)).at("/items/0/stats");
        assertThat(stats).isEqualTo(saved.path("courseStats"));
        assertThat(stats.path("notRecorded").asInt(-1)).isEqualTo(3);
        assertThat(stats.path("failed").asInt(-1)).isOne();
        var groups = ok(getReq("/api/teacher/gradebook", teacher)).get("groups");
        var group = java.util.stream.StreamSupport.stream(groups.spliterator(), false)
                .filter(g -> "grp_02a".equals(g.path("groupId").asText())).findFirst().orElseThrow();
        assertThat(group.path("recorded").asInt(-1)).isOne();
        assertThat(group.path("below60").asInt(-1)).isOne();
        var sheet = ok(getReq(WEB_SHEET, teacher));
        assertThat(sheet.has("publicationHold")).isFalse();
        assertThat(sheet.path("classRecorded").asInt(-1)).isOne();
        assertThat(sheet.at("/scores/3/score").asDouble(-1)).isZero();
        var missing = ok(getReq(WEB_SHEET + "?filter=missing", teacher));
        assertThat(missing.path("total").asInt(-1)).isEqualTo(3);
        assertThat(missing.path("recorded").asInt(-1)).isZero();
        assertThat(missing.at("/scores/1/examState").asText()).isEqualTo("ABSENT");
        assertThat(missing.at("/scores/2/examState").asText()).isEqualTo("DEFERRED");
        assertThat(ok(getReq(WEB_SHEET + "?filter=failed", teacher)).at("/scores/0/studentId").asText())
                .isEqualTo("stu_0104");
        expect(409, postReq(WEB_SHEET + "/confirm?version=3", teacher, "{}"));
        assertThat(ok(getReq(WEB_SHEET, teacher))).isEqualTo(sheet);
    }

    @Test void classroomKeepsDeferredAndAbsentDraftsEditableUntilActualMarksAreAvailable() throws Exception {
        String teacher = teacherToken();
        String student = login("s2026010103");
        ok(putReq(COMPONENTS, teacher, mixedMarks(2, "90", ABSENCE, DEFERRAL)));
        var before = ok(getReq(WEB_SHEET, teacher));
        var blocked = expect(409, postReq(WEB_SHEET + "/confirm?version=3", teacher, "{}"));
        assertThat(blocked.path("error").asText()).isEqualTo("INCOMPLETE_SHEET");
        assertThat(blocked.at("/notRecorded/0/studentId").asText()).isEqualTo("stu_0102");
        assertThat(blocked.at("/notRecorded/1/studentId").asText()).isEqualTo("stu_0103");
        assertThat(ok(getReq(WEB_SHEET, teacher))).isEqualTo(before);
        assertThat(ok(getReq("/api/student/courses?status=UNPUBLISHED", student)).toString()).contains("crs_02");
        ok(putReq(COMPONENTS, teacher, mixedMarks(3, "90", GRADED, DEFERRAL)));
        expect(409, postReq(WEB_SHEET + "/confirm?version=4", teacher, "{}"));
        ok(putReq(COMPONENTS, teacher, mixedMarks(4, "90", GRADED, GRADED)));
        ok(postReq(WEB_SHEET + "/confirm?version=5", teacher, "{}"));
        var published = ok(getReq(WEB_SHEET, teacher));
        assertThat(published.path("locked").asBoolean()).isTrue();
        assertThat(published.at("/scores/3/score").asDouble(-1)).isZero();
        var result = ok(getReq("/api/student/courses?status=PASSED", student));
        assertThat(result.path("items")).anySatisfy(item -> {
            assertThat(item.path("courseId").asText()).isEqualTo("crs_02");
            assertThat(item.path("score").asDouble(-1)).isEqualTo(86);
        });
        expect(409, putReq(COMPONENTS, teacher, mixedMarks(6, "80", GRADED, GRADED)));
        assertThat(ok(getReq(WEB_SHEET, teacher))).isEqualTo(published);
    }

    @Test void classroomWillNotFinalizeAnApprovedDeferralFromAnExistingDraft() throws Exception {
        jdbc.update("UPDATE campus_term SET ends_on='2099-12-31' WHERE term_id='term_autumn'");
        jdbc.update("UPDATE campus_session SET session_date='2030-06-01' WHERE session_id='exam_01'");
        String teacher = teacherToken();
        String requests = "/api/academic/requests";
        String id = ok(postReq(requests, studentToken(), """
                {"kind":"DEFER","reason":"病假须核实","sessionId":"exam_01","evidence":"校医院证明 A01"}
                """)).get("id").asText();
        String decision = requests + "/" + id + "/decision";
        String approve = """
                {"action":"APPROVE","version":%d,"note":"已查阅记录"}
                """;
        assertThat(ok(postReq(decision, teacher, approve.formatted(1))).path("status").asText()).isEqualTo("OFFICE");
        assertThat(ok(postReq(decision, login("admin01"), approve.formatted(2))).path("status").asText())
                .isEqualTo("APPROVED");
        String sheet = "/api/teacher/courses/crs_01/scoresheets/grp_01a";
        var before = ok(getReq(sheet, teacher));
        assertThat(before.path("classRecorded").asInt(-1)).isEqualTo(3);
        assertThat(before.at("/scores/0/examState").asText()).isEqualTo("DEFERRED");
        String hold = before.path("publicationHold").asText();
        assertThat(hold).contains("已批准缓考", "教务", "扩展模式");
        assertThat(ok(getReq(sheet + "?page=2&pageSize=1", teacher)).path("publicationHold").asText())
                .isEqualTo(hold);
        var edit = expect(409, putReq(sheet, teacher, """
                {"version":7,"scores":[{"studentId":"stu_0101","score":90}]}
                """));
        assertThat(edit.path("error").asText()).isEqualTo("DEFER_APPROVED");
        assertThat(edit.path("message").asText()).isEqualTo(hold);
        assertThat(before.path("version").asInt()).isEqualTo(7);
        assertThat(before.path("locked").asBoolean(true)).isFalse();
        var response = expect(409, postReq(sheet + "/confirm?version=7", teacher, "{}"));
        assertThat(response.path("error").asText()).isEqualTo("INCOMPLETE_SHEET");
        assertThat(response.at("/notRecorded/0/studentId").asText()).isEqualTo("stu_0101");
        assertThat(ok(getReq(sheet, teacher))).isEqualTo(before);

        // A hold applies to publication. Work on another learner must still survive a full-class save.
        var draft = om.createObjectNode().put("version", 7);
        var rows = draft.putArray("scores");
        for (var original : before.path("scores")) {
            rows.addObject().put("studentId", original.path("studentId").asText()).set("score", original.get("score"));
        }
        ((ObjectNode) rows.get(3)).put("score", 89);
        draft.putArray("editedStudentIds").add(rows.at("/3/studentId").asText());
        ok(putReq(sheet, teacher, draft.toString()));
        var saved = ok(getReq(sheet, teacher));
        assertThat(saved.path("version").asInt()).isEqualTo(8);
        assertThat(saved.path("publicationHold").asText()).isEqualTo(hold);
        assertThat(saved.at("/scores/3/score").asDouble(-1)).isEqualTo(89);
        assertThat(saved.at("/scores/0/examState").asText()).isEqualTo("DEFERRED");
        assertThat(saved.at("/scores/0/score").isNull()).isTrue();
        assertThat(saved.at("/scores/1/score").asDouble(-1)).isZero();
        expect(409, postReq(sheet + "/confirm?version=8", teacher, "{}"));
        assertThat(ok(getReq(sheet, teacher))).isEqualTo(saved);
    }

    @Test void fourStudentExampleCountsZeroButNeverTreatsABlankAsFailure() throws Exception {
        String teacher = teacherToken();
        var initial = ok(getReq(WEB_SHEET, teacher));
        assertThat(initial.path("classTotal").asInt(-1)).isEqualTo(4);
        assertThat(initial.at("/scores/0/score").isNull()).isTrue();
        assertThat(initial.at("/scores/1/score").asDouble(-1)).isZero();
        assertThat(initial.at("/scores/2/score").asDouble(-1)).isEqualTo(59.9);
        assertThat(initial.at("/scores/3/score").asDouble(-1)).isEqualTo(60);
        assertThat(initial.path("version").asInt()).isEqualTo(2);
        assertWebStats(teacher, 1, 2);

        int version = 2;
        for (boolean clearZero : new boolean[]{true, false}) {
            var request = om.createObjectNode().put("version", version);
            var rows = request.putArray("scores");
            for (var row : initial.path("scores")) {
                rows.addObject().put("studentId", row.path("studentId").asText()).set("score", row.get("score"));
            }
            if (clearZero) ((ObjectNode) rows.get(1)).putNull("score");
            request.putArray("editedStudentIds").add(rows.at("/1/studentId").asText());
            var saved = ok(putReq(WEB_SHEET, teacher, request.toString()));
            version++;
            assertThat(saved.path("version").asInt()).isEqualTo(version);
            assertThat(saved.path("courseStats"))
                    .isEqualTo(assertWebStats(teacher, clearZero ? 2 : 1, clearZero ? 1 : 2));
            var readBack = ok(getReq(WEB_SHEET, teacher));
            if (clearZero) assertThat(readBack.at("/scores/1/score").isNull()).isTrue();
            else assertThat(readBack.at("/scores/1/score").asDouble(-1)).isZero();
            var missing = expect(409, postReq(WEB_SHEET + "/confirm?version=" + version, teacher, "{}"));
            assertThat(missing.path("error").asText()).isEqualTo("INCOMPLETE_SHEET");
            assertThat(missing.path("notRecorded").size()).isEqualTo(clearZero ? 2 : 1);
            assertThat(ok(getReq(WEB_SHEET, teacher))).isEqualTo(readBack);
        }
    }

    private com.fasterxml.jackson.databind.JsonNode assertWebStats(String teacher, int missing, int failed)
            throws Exception {
        var course = ok(getReq("/api/teacher/courses?q=WEB-101", teacher)).at("/items/0");
        assertThat(course.path("courseId").asText()).isEqualTo("crs_02");
        var stats = course.path("stats");
        assertThat(stats.path("totalStudents").asInt(-1)).isEqualTo(4);
        assertThat(stats.path("notRecorded").asInt(-1)).isEqualTo(missing);
        assertThat(stats.path("failed").asInt(-1)).isEqualTo(failed);
        return stats;
    }
}
