package com.example.sms.workspace;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class WriteSnapshotTest extends ApiTestSupport {
    private static final String COURSE = "/api/teacher/courses/ws1/members";
    private static final String BULK = COURSE + ":bulk";
    private static final String REQUEST = "/api/academic/requests";
    private static final String CLASS = "cls_01";
    private static final String SLOT = """
            {"courseId":"ws1","date":"2035-03-06","roomId":"rm_a","start":"08:00","end":"09:00"}
            """;
    private String teacher, admin;

    @BeforeEach
    void setup() throws Exception {
        teacher = teacherToken();
        admin = login("admin01");
        jdbc.update("INSERT INTO campus_term VALUES ('ws','核对预览','2020-01-01','2099-12-31')");
        for (int i = 1; i <= 2; i++) {
            jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES (?,?,?,'t_01',CURRENT_TIMESTAMP)",
                    "ws"+i, "WS-"+i, "水彩"+i);
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?,'ws',?,2,50)",
                    "ws"+i, "WS-"+i);
        }
    }

    private void edit() throws Exception {
        ok(putReq("/api/campus/offerings/ws1", admin, """
                {"code":"WS-X","name":"代数","revision":0,"expectedTeacherId":"t_01"}
                """));
    }

    private String courseVersion() throws Exception {
        return ok(getReq(COURSE, teacher)).path("courseVersion").asText();
    }

    private String reviewed() throws Exception {
        var preview = ok(postReq(BULK, teacher, """
                {"classId":"cls_01","dryRun":true}
                """));
        return om.writeValueAsString(Map.of("classId", CLASS, "dryRun", false, "preview", preview.path("preview")));
    }

    private int count(String from) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM " + from, Integer.class);
    }

    private void empty() {
        for (String table : new String[]{"course_member", "course_group", "scoresheet", "campus_waitlist"})
            assertThat(count(table+" WHERE course_id IN ('ws1','ws2')")).as(table).isZero();
    }

    @Test
    void staleCourseBlocksPreviewCommitAndSingleAddUntilRefresh() throws Exception {
        String seen = courseVersion();
        String old = reviewed();
        edit();
        expect(409, postReq(BULK, teacher, old));
        expect(409, postReq(BULK, teacher, om.writeValueAsString(Map.of(
                "dryRun", true, "classId", CLASS, "expectedCourseVersion", seen))));
        expect(409, postReq(COURSE, teacher, "{\"studentId\":\"stu_0101\"}"));
        expect(409, postReq(COURSE, teacher, om.writeValueAsString(Map.of(
                "studentId","stu_0101","expectedCourseVersion",seen))));
        empty();
        assertThat(courseVersion()).isNotBlank().isNotEqualTo(seen);
        ok(postReq(COURSE, teacher, om.writeValueAsString(Map.of(
                "studentId","stu_0101","expectedCourseVersion",courseVersion()))));
        assertThat(ok(postReq(BULK, teacher, reviewed())).path("added").asInt()).isEqualTo(5);
    }

    @Test
    void replacingOneOfSixOutsideTheThreeRowSampleCannotChangeTheWrite() throws Exception {
        var before = ok(postReq(BULK, teacher, "{\"classId\":\"cls_01\",\"dryRun\":true}"));
        assertThat(before.path("sample").size()).isEqualTo(3);
        assertThat(before.path("roster").size()).isEqualTo(6);
        assertThat(before.at("/roster/5/sno").asText()).isEqualTo("2026010106");
        String old = om.writeValueAsString(Map.of("classId", CLASS, "preview", before.get("preview")));
        jdbc.update("UPDATE student SET class_id='cls_02' WHERE student_id='stu_0106'");
        jdbc.update("UPDATE student SET class_id='cls_01' WHERE student_id='stu_0201'");
        assertThat(count("student WHERE class_id='cls_01'")).isEqualTo(6);
        assertThat(expect(409, postReq(COURSE+"/bulk", teacher, old)).path("error").asText())
                .isEqualTo("ROSTER_CHANGED");
        empty();
        String fresh = reviewed();
        assertThat(ok(postReq(BULK, teacher, fresh)).path("added").asInt()).isEqualTo(6);
        assertThat(ok(postReq(BULK, teacher, fresh)).path("added").asInt(-1)).isZero();
        assertThat(count("course_member WHERE course_id='ws1' AND student_id='stu_0201'")).isOne();
        assertThat(count("course_member WHERE course_id='ws1' AND student_id='stu_0106'")).isZero();
    }

    @Test
    void missingTamperedOrReusedPreviewCannotWrite() throws Exception {
        String review = reviewed();
        expect(409, postReq(BULK, teacher,"{\"classId\":\"cls_01\",\"dryRun\":false}"));
        expect(409, postReq(BULK, teacher, review.replace(CLASS,"cls_02")));
        expect(409, postReq(BULK.replace("ws1","ws2"), teacher, review));
        expect(409, postReq(BULK, teacher, "{\"classId\":\"cls_01\",\"preview\":{}}"));
        empty();
    }

    @Test
    void changedMembershipInvalidatesAdditionsEvenIfClassIsUnchanged() throws Exception {
        ok(postReq(COURSE,teacher,"{\"studentId\":\"stu_0101\"}"));
        String old = reviewed();
        ok(deleteReq(COURSE+"/stu_0101",teacher));
        expect(409, postReq(BULK,teacher,old));
        empty();
    }

    @Test
    void changedClassNameAndUnscheduledCourseNameAlsoInvalidateTheReview() throws Exception {
        String path="/api/teacher/courses/crs_04/members:bulk";
        var review=ok(postReq(path,teacher,"{\"classId\":\"cls_01\",\"dryRun\":true}"));
        String body=om.writeValueAsString(Map.of("classId",CLASS,"preview",review.path("preview")));
        jdbc.update("UPDATE school_class SET name='新班名' WHERE class_id='cls_01'");
        expect(409,postReq(path,teacher,body));
        review=ok(postReq(path,teacher,"{\"classId\":\"cls_01\",\"dryRun\":true}"));
        jdbc.update("UPDATE course SET name='新课名' WHERE course_id='crs_04'");
        expect(409,postReq(path,teacher,om.writeValueAsString(Map.of("classId",CLASS,"preview",review.path("preview")))));
        assertThat(count("course_member WHERE course_id='crs_04'")).isZero();
    }

    private String extra(String code, int revision) throws Exception {
        return om.writeValueAsString(Map.of("kind","EXTRA","reason","补课","slot",om.readTree(SLOT),
                "courseId","ws1","expectedCode",code,"expectedRevision",revision));
    }

    private JsonNode approve(String id, int expected) throws Exception {
        return expect(expected,postReq(REQUEST+"/"+id+"/decision",admin,
                "{\"action\":\"APPROVE\",\"version\":1,\"note\":\"已核对\"}"));
    }

    @Test
    void extraClassRejectsOutdatedAndInconsistentTargets() throws Exception {
        edit();
        int notes = count("campus_notice");
        expect(409,postReq(REQUEST,teacher,extra("WS-1",0)));
        ObjectNode inconsistent = (ObjectNode) om.readTree(extra("WS-X",1));
        expect(409,postReq(REQUEST,teacher,inconsistent.put("courseId","ws2").toString()));
        expect(409,postReq(REQUEST,teacher,"{\"kind\":\"EXTRA\",\"reason\":\"旧请求\",\"slot\":"+SLOT+"}"));
        expect(400,postReq(REQUEST,teacher,extra("WS-X",1).replace("2035-03-06","2100-01-01")));
        assertThat(count("academic_request")).isZero();
        assertThat(count("campus_notice")).isEqualTo(notes);
        var req=ok(postReq(REQUEST,teacher,extra("WS-X",1)));
        approve(req.path("id").asText(),200);
        assertThat(count("campus_session WHERE course_id='ws1'")).isOne();
    }

    @Test
    void extraClassIsRevalidatedWhenApproved() throws Exception {
        String id = ok(postReq(REQUEST, teacher, extra("WS-1",0))).get("id").asText();
        jdbc.update("UPDATE campus_offering SET revision=revision+1,capacity=49 WHERE course_id='ws1'");
        approve(id,409);
        assertThat(count("campus_session WHERE course_id='ws1'")).isZero();
        assertThat(count("academic_request WHERE status='OFFICE'")).isOne();
    }

    private String move(String id, String slot) {
        return "{\"kind\":\"MOVE\",\"reason\":\"调课\",\"sessionId\":\""+id+"\",\"sessionVersion\":1,\"slot\":"+slot+"}";
    }

    @Test
    void identicalSlotCannotBeSubmittedOrApprovedAndARoomOnlyMoveIsReal() throws Exception {
        ok(postReq(COURSE,teacher,"{\"studentId\":\"stu_0101\"}"));
        String session=ok(postReq("/api/schedule/sessions",teacher,
                "{\"kind\":\"CLASS\",\"rows\":["+SLOT+"]}")).at("/saved/0").asText();
        int notes=count("campus_notice");
        expect(409,postReq(REQUEST,teacher,move(session,SLOT)));
        expect(400,postReq(REQUEST,teacher,move(session,SLOT.replace("2035-03-06","2100-01-01"))));
        assertThat(count("academic_request")).isZero();
        assertThat(count("campus_notice")).isEqualTo(notes);
        String valid=SLOT.replace("rm_a","rm_b");
        String id=ok(postReq(REQUEST,teacher,move(session,valid))).get("id").asText();
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?",SLOT,id);
        int pending=count("campus_notice");
        approve(id,409);
        assertThat(count("academic_request WHERE status='OFFICE'")).isOne();
        assertThat(count("campus_notice")).isEqualTo(pending);
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?",valid,id);
        approve(id,200);
        assertThat(count("campus_session WHERE course_id='ws1' AND room_id='rm_b' AND version=2")).isOne();
        assertThat(count("campus_notice WHERE tab_name='timetable' AND recipient='stu_0101' AND event_key LIKE 'move-%'")).isOne();
    }
}
