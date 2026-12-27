package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class CourseLifecycleTest extends ApiTestSupport {
    private static final String CATALOG = "/api/campus/offerings";
    private static final String COURSES = "/api/teacher/courses/";
    private static final String ENROLL = "/api/schedule/enroll/";
    private static final String CODE = "ALGEBRA-LONG-2024";

    private String term(String admin, String title) throws Exception {
        return ok(postReq("/api/campus/terms",admin,"""
                {"title":"%s","start":"2000-01-01","end":"2199-12-31"}
                """.formatted(title))).get("termId").asText();
    }

    private String offering(String term, String teacher) {
        return """
                {"teacherId":"%s","code":"%s","name":"Linear Algebra","termId":"%s","capacity":40,"credits":3}
                """.formatted(teacher,CODE,term);
    }

    private String open(String admin, String term, String teacher) throws Exception {
        return ok(postReq(CATALOG,admin,offering(term,teacher))).get("courseId").asText();
    }

    private String capacityEdit(int revision, int capacity) {
        return """
                {"expectedTeacherId":"t_01","revision":%d,"code":"%s","name":"Linear Algebra","capacity":%d}
                """.formatted(revision, CODE, capacity);
    }

    private String queuedCourse(String admin, String... applicants) throws Exception {
        String create = offering(term(admin, "调额学期"), "t_01").replace("\"capacity\":40", "\"capacity\":1");
        String id = ok(postReq(CATALOG, admin, create)).get("courseId").asText();
        ok(postReq(ENROLL + id, studentToken(), "{}"));
        for (String applicant : applicants) {
            assertThat(ok(postReq(ENROLL + id, login(applicant), "{}")).path("status").asText()).isEqualTo("WAITING");
        }
        return id;
    }

    private JsonNode find(JsonNode items, String courseId) {
        for (JsonNode item : items)
            if (courseId.equals(item.path("courseId").asText())) return item;
        throw new AssertionError("Missing course " + courseId);
    }

    @Test void courseCorrectionsTrimNamesWithoutNormalizingOptimisticLockValues() throws Exception {
        String teacher = teacherToken(), path = COURSES + "crs_04";
        String edit = """
                {"expectedCode":"PY-101","expectedName":"Python 程序设计","code":"PY-102","name":"%s"}
                """;
        expect(400, putReq(path, teacher, edit.formatted("\u00a0")));
        expect(409, putReq(path, teacher, edit.formatted("Python").replace("程序设计", "程序设计\u00a0")));
        String name = "甲".repeat(100);
        var saved = ok(putReq(path, teacher, edit.formatted("\u3000" + name + "\u00a0")));
        assertThat(saved.path("name").asText()).isEqualTo(name);
    }

    @Test void officeRejectsInvisibleNamesBeforeCreatingOrRevisingAnOffering() throws Exception {
        String admin = login("admin01"), term = term(admin, "课程名称校验");
        String input = offering(term, "t_01");
        expect(400, postReq(CATALOG, admin, input.replace("Linear Algebra", "\u00a0")));
        String id = ok(postReq(CATALOG, admin, input.replace("Linear Algebra", "\u3000代数\u00a0")))
                .path("courseId").asText();
        assertThat(jdbc.queryForObject("SELECT name FROM course WHERE course_id=?", String.class, id))
                .isEqualTo("代数");
        String edit = """
                {"expectedTeacherId":"t_01","revision":0,"code":"ALGEBRA-LONG-2024","name":"%s"}
                """;
        expect(400, putReq(CATALOG + "/" + id, admin, edit.formatted("\u3000\u00a0")));
        var changed = ok(putReq(CATALOG + "/" + id, admin, edit.formatted("\u00a0线性代数\u3000")));
        assertThat(changed.path("revision").asInt()).isOne();
        assertThat(jdbc.queryForObject("SELECT name FROM course WHERE course_id=?", String.class, id))
                .isEqualTo("线性代数");
    }

    @Test void onlyOwnerMayCorrectUnusedUnassignedCourseAndStaleFormCannotOverwrite() throws Exception {
        String teacher=teacherToken(), other=teacher2Token(), path=COURSES+"crs_04";
        String edit="""
                {"expectedCode":"PY-101","expectedName":"Python 程序设计","code":"PY-102","name":"Python 基础"}
                """;
        expect(403,putReq(path,other,edit));
        expect(400,putReq(path,teacher,edit.replace("PY-102","DB-201")));
        expect(400,putReq(path,teacher,edit.replace("PY-102","py*")));
        expect(409,putReq(COURSES+"crs_01",teacher,edit));
        assertThat(expect(409,putReq(COURSES+"crs_05",other,edit.replace("PY-101","PY-301")
                .replace("Python 程序设计","Python 程序设计（提高）"))).path("error").asText()).isEqualTo("COURSE_HISTORY");
        var saved=ok(putReq(path,teacher,edit));
        assertThat(saved.path("code").asText()).isEqualTo("PY-102");
        assertThat(saved.path("name").asText()).isEqualTo("Python 基础");
        expect(409,putReq(path,teacher,edit.replace("PY-102","PY-103")));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log WHERE action_name='修改未归档课程'",
                Integer.class)).isOne();
    }

    @Test void parallelSectionsCannotDuplicateMembershipOwnerOrCreditsAndReopensKeepCatalogCode() throws Exception {
        String admin=login("admin01"), student=studentToken(), term=term(admin,"第一次开课");
        String a=open(admin,term,"t_01");
        expect(409,postReq(CATALOG,admin,offering(term,"t_01")));
        expect(409,postReq(CATALOG,admin,offering(term,"t_02").replace("credits\":3","credits\":4")));
        String b=open(admin,term,"t_02");
        expect(409,postReq("/api/campus/courses/"+a+"/handoff",admin,"{\"from\":\"t_01\",\"to\":\"t_02\"}"));
        ok(postReq(ENROLL+a,student,"{}"));
        expect(409,postReq(ENROLL+b,student,"{}"));
        String c=open(admin,term(admin,"再次开课"),"t_01");
        ok(postReq(ENROLL+c,student,"{}"));
        var studentRows=ok(getReq("/api/student/courses",student)).path("items");
        assertThat(find(studentRows,a).path("code").asText()).isEqualTo(CODE);
        assertThat(find(studentRows,c).path("code").asText()).isEqualTo(CODE);
        assertThat(find(studentRows,c).path("termTitle").asText()).isEqualTo("再次开课");
        var teacherRows=ok(getReq("/api/teacher/courses?q="+CODE,teacherToken())).path("items");
        assertThat(teacherRows).hasSize(2);
        assertThat(find(teacherRows,c).path("code").asText()).isEqualTo(CODE);
        assertThat(jdbc.queryForObject("SELECT COUNT(DISTINCT code) FROM course WHERE course_id IN (?,?,?)",
                Integer.class,a,b,c)).isEqualTo(3);
    }

    @Test void archiveRejectsStudentsAlreadyInAnotherSection() throws Exception {
        String admin=login("admin01"), term=term(admin,"归档冲突");
        String same=offering(term,"t_01").replace(CODE,"PY-301").replace("Linear Algebra","Python 程序设计（提高）");
        String course=ok(postReq(CATALOG,admin,same)).get("courseId").asText();
        ok(postReq(ENROLL+course,studentToken(),"{}"));
        String archive=same.replace("t_01","t_02").replace("{","{\"existingId\":\"crs_05\",");
        assertThat(expect(409,postReq(CATALOG,admin,archive)).path("error").asText()).isEqualTo("ENROLLMENT_CONFLICT");
    }

    @Test void offeringChangesRequireRevisionAndCurrentTeacherAndPreserveInternalId() throws Exception {
        String admin=login("admin01"), term=term(admin,"可编辑开课");
        String id=open(admin,term,"t_01"), path=CATALOG+"/"+id;
        String change="""
                {"expectedTeacherId":"t_01","revision":0,"code":"MATH-LONG-2024","name":"数学基础",
                 "addOpensOn":"2001-01-01","addClosesOn":"2199-11-02","dropClosesOn":"2199-10-02"}
                """;
        expect(403,putReq(path,teacherToken(),change));
        expect(400,putReq(path,admin,change.replace("\"revision\":0,","")));
        expect(409,putReq(path,admin,change.replace("t_01","t_02")));
        expect(400,putReq(path,admin,change.replace("2001-01-01","2199-10-03")));
        assertThat(ok(putReq(path,admin,change)).path("revision").asInt()).isOne();
        expect(409,putReq(path,admin,change));
        assertThat(jdbc.queryForObject("SELECT code FROM course WHERE course_id=?",String.class,id)).isEqualTo(CODE);
        expect(400,postReq("/api/teacher/courses",teacherToken(),"{\"code\":\"MATH-LONG-2024\",\"name\":\"已占用\"}"));
        ok(postReq(CATALOG,admin,offering(term,"t_02").replace(CODE,"MATH-LONG-2024").replace("Linear Algebra","数学基础")));
        String current = studentToken();
        expect(409,postReq(ENROLL+id,current,"{}"));
        ok(postReq(ENROLL+id+"?expectedRevision=1&expectedTeacherId=t_01&expectedCode=MATH-LONG-2024",current,"{}"));
        String next=change.replace("revision\":0","revision\":1");
        expect(409,putReq(path,admin,next.replace("数学基础","教学记录不可改")));
        assertThat(ok(putReq(path,admin,next.replace("2199-10-02","2199-10-05"))).path("revision").asInt()).isEqualTo(2);
    }

    @Test void expansionPromotesByTicketUpToTheSmallestExamRoomAndNotifiesOnlyOnce() throws Exception {
        String admin = login("admin01"), id = queuedCourse(admin, "s2026010104", "s2026010103", "s2026010102");
        jdbc.update("INSERT INTO campus_room(room_id,name,capacity) VALUES ('exam3','机房',3)");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at) VALUES
                ('lesson',?,'rm_a','CLASS','2031-06-01','08:00','09:00'),
                ('exam',?,'exam3','EXAM','2031-06-02','08:00','09:00')
                """, id, id);
        String path = CATALOG + "/" + id;
        assertThat(ok(putReq(path, admin, capacityEdit(0, 5))).path("revision").asInt()).isOne();
        expect(409, putReq(path, admin, capacityEdit(0, 6)));
        assertThat(jdbc.queryForObject("SELECT capacity FROM campus_offering WHERE course_id=?", Integer.class, id))
                .isEqualTo(5);
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=?", String.class, id))
                .containsExactlyInAnyOrder("stu_0101", "stu_0104", "stu_0103");
        assertThat(jdbc.queryForList("SELECT student_id FROM campus_waitlist WHERE course_id=?", String.class, id))
                .containsExactly("stu_0102");
        assertThat(jdbc.queryForList("SELECT recipient FROM campus_notice WHERE event_key LIKE 'wait-ok-%'", String.class))
                .containsExactlyInAnyOrder("stu_0104", "stu_0103");
        assertThat(jdbc.queryForObject("""
                SELECT summary FROM campus_notice WHERE recipient_role='TEACHER' AND recipient='t_01' AND event_key=?
                """, String.class, "offering-" + id + "-1")).contains("容量 1 → 5");
        assertThat(jdbc.queryForObject("SELECT details FROM campus_log WHERE action_name='修改开课'", String.class))
                .contains(id, "容量 1 → 5");
    }

    @Test void shrinkCannotRemoveMembersOrPartiallySaveAnotherChange() throws Exception {
        String admin = login("admin01"), id = open(admin, term(admin, "缩容学期"), "t_01"), path = CATALOG + "/" + id;
        ok(postReq(ENROLL + id, studentToken(), "{}"));
        ok(postReq(ENROLL + id, login("s2026010102"), "{}"));
        String invalid = capacityEdit(0, 1).replace("}", ",\"addClosesOn\":\"2001-01-01\"}");
        var result = expect(409, putReq(path, admin, invalid));
        assertThat(result.path("error").asText()).isEqualTo("CAPACITY");
        assertThat(result.path("message").asText()).contains("2");
        assertThat(jdbc.queryForObject("""
                SELECT COUNT(*) FROM campus_offering WHERE course_id=? AND revision=0 AND capacity=40 AND add_closes_on IS NULL
                """, Integer.class, id)).isOne();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_log WHERE action_name='修改开课'", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'offering-%'", Integer.class)).isZero();
        ok(putReq(path, admin, capacityEdit(0, 2)));
        String third=login("s2026010103");
        expect(409,postReq(ENROLL+id,third,"{}"));
        assertThat(ok(postReq(ENROLL + id+"?expectedRevision=1&expectedTeacherId=t_01&expectedCode="+CODE, third, "{}")).path("status").asText()).isEqualTo("WAITING");
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=?", String.class, id))
                .containsExactlyInAnyOrder("stu_0101", "stu_0102");
    }

    @Test void capacityRequiresAdminValidWholeSeatsAndAnUnfinishedTerm() throws Exception {
        String admin = login("admin01"), term = term(admin, "调额校验"), id = open(admin, term, "t_01");
        String path = CATALOG + "/" + id, edit = capacityEdit(0, 5000);
        expect(403, putReq(path, teacherToken(), edit));
        expect(403, putReq(path, studentToken(), edit));
        expect(409, putReq(path, admin, edit.replace("t_01", "t_02")));
        for (String invalid : new String[]{"0", "5001", "2.5"}) {
            assertThat(expect(400, putReq(path, admin, edit.replace("5000", invalid)))
                    .path("fieldErrors").path(0).path("field").asText()).isEqualTo("capacity");
        }
        ok(putReq(path, admin, edit));
        jdbc.update("UPDATE campus_term SET ends_on='2001-01-01' WHERE term_id=?", term);
        assertThat(expect(409, putReq(path, admin, capacityEdit(1, 1))).path("error").asText()).isEqualTo("TERM_CLOSED");
        assertThat(jdbc.queryForObject("SELECT capacity FROM campus_offering WHERE course_id=?", Integer.class, id))
                .isEqualTo(5000);
    }

    @Test void expansionRespectsEditedDatesAndDateOnlyClientsKeepTheNewCapacity() throws Exception {
        String admin = login("admin01"), id = queuedCourse(admin, "s2026010102", "s2026010103", "s2026010104");
        String path = CATALOG + "/" + id;
        ok(putReq(path, admin, capacityEdit(0, 2).replace("}", ",\"addOpensOn\":\"2199-01-01\"}")));
        ok(putReq(path, admin, capacityEdit(1, 3).replace("}", ",\"addClosesOn\":\"2001-01-01\"}")));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id=?", Integer.class, id)).isOne();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'wait-ok-%'", Integer.class)).isZero();
        ok(putReq(path, admin, capacityEdit(2, 3).replace(",\"capacity\":3", "")));
        assertThat(jdbc.queryForObject("SELECT capacity FROM campus_offering WHERE course_id=?", Integer.class, id)).isEqualTo(3);
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=?", String.class, id))
                .containsExactlyInAnyOrder("stu_0101", "stu_0102", "stu_0103");
    }

    @Test void invalidWindowFailsBeforeCreationAndNewDatesAreStored() throws Exception {
        String admin=login("admin01"), term=term(admin,"选退课日期");
        String create=offering(term,"t_01").replace("}",",\"addOpensOn\":\"2026-01-01\","
                +"\"addClosesOn\":\"2026-06-01\",\"dropClosesOn\":\"2026-07-01\"}");
        expect(400,postReq(CATALOG,admin,create.replace("2026-06-01","2200-01-01")));
        expect(400,postReq(CATALOG,admin,create.replace("2026-06-01","2025-12-31")));
        String id=ok(postReq(CATALOG,admin,create)).path("courseId").asText();
        assertThat(jdbc.queryForObject("SELECT add_opens_on FROM campus_offering WHERE course_id=?",LocalDate.class,id))
                .isEqualTo(LocalDate.of(2026,1,1));
    }

    @Test void windowBoundariesAndInvalidTermsCannotPartiallyCreateAnOffering() throws Exception {
        String admin = login("admin01");
        for (String dates : new String[]{"1899-12-31/1900-01-01", "2200-01-01/2201-01-01", "2026-01-02/2026-01-01"}) {
            String[] pair = dates.split("/");
            expect(400, postReq("/api/campus/terms", admin, """
                    {"title":"invalid","start":"%s","end":"%s"}
                    """.formatted(pair[0], pair[1])));
        }
        String term = term(admin, "日期边界");
        String create = offering(term, "t_01");
        for (String field : new String[]{"addOpensOn", "addClosesOn", "dropClosesOn"}) {
            for (String date : new String[]{"1899-12-31", "2200-01-01"}) {
                String invalid = create.replace("}", ",\"" + field + "\":\"" + date + "\"}");
                assertThat(expect(400, postReq(CATALOG, admin, invalid)).path("error").asText())
                        .isEqualTo("WINDOW_DATES");
            }
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_offering WHERE term_id=?", Integer.class, term)).isZero();
        ok(postReq(CATALOG, admin, create.replace("}", ",\"addOpensOn\":\"2199-12-31\"}")));
    }

    @Test void oneSectionCannotRenameItsPeersOrRewriteARequiredOrClosedSubject() throws Exception {
        String admin = login("admin01"), term = term(admin, "平行班改名");
        String id = open(admin, term, "t_01"), path = CATALOG + "/" + id;
        open(admin, term, "t_02");
        String edit = """
                {"expectedTeacherId":"t_01","revision":0,"code":"%s","name":"New name"}
                """.formatted(CODE);
        assertThat(expect(409, putReq(path, admin, edit)).path("error").asText()).isEqualTo("SECTION_MISMATCH");
        expect(409, putReq(CATALOG + "/missing", admin, edit));
        expect(409, postReq("/api/campus/courses/" + id + "/handoff", admin, """
                {"from":"t_01","to":"t_01"}
                """));
        jdbc.update("UPDATE campus_term SET ends_on='2001-01-01' WHERE term_id=?", term);
        assertThat(expect(409, putReq(path, admin, edit)).path("error").asText()).isEqualTo("TERM_CLOSED");
        jdbc.update("""
                INSERT INTO result_required(class_id,subject_code,course_name,credits,created_by,created_at)
                VALUES ('cls_01',?,'Linear Algebra',3,'test',CURRENT_TIMESTAMP)
                """, CODE);
        assertThat(expect(409, putReq(path, admin, edit)).path("error").asText()).isEqualTo("REQUIRED_SUBJECT");
        assertThat(jdbc.queryForObject("SELECT revision FROM campus_offering WHERE course_id=?", Integer.class, id)).isZero();
    }

    @Test void oldArchiveFormMustMatchCodeAndNameAndCannotAttachAnOfferingTwice() throws Exception {
        String admin = login("admin01"), term = term(admin, "归档校验");
        String form = offering(term, "t_01").replace(CODE, "PY-101")
                .replace("Linear Algebra", "Python 程序设计").replace("{", "{\"existingId\":\"crs_04\",");
        expect(409, postReq(CATALOG, admin, form.replace("PY-101", "PY-102")));
        expect(409, postReq(CATALOG, admin, form.replace("Python", "Java")));
        ok(postReq(CATALOG, admin, form));
        expect(409, postReq(CATALOG, admin, form.replace(term, term(admin, "再次归档"))));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_offering WHERE course_id='crs_04'", Integer.class)).isOne();
    }

    @Test void catalogRejectsUnboundedQueriesAndHidesOthersTimetablesFromTeachers() throws Exception {
        String teacher = teacherToken();
        for (String query : new String[]{"q=" + "x".repeat(101), "termId=" + "t".repeat(33),
                "size=101", "page=0", "size=0"}) {
            expect(400, getReq("/api/schedule/enroll?" + query, teacher));
        }
        expect(403, getReq(ENROLL + "crs_01/sessions", teacher2Token()));
        ok(getReq(ENROLL + "crs_01/sessions", teacher));
        expect(404, getReq(ENROLL + "absent/sessions", studentToken()));
    }
}
