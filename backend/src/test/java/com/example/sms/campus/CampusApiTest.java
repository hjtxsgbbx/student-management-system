package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class CampusApiTest extends ApiTestSupport {
    static final String API="/api/campus";
    static final String OFFICE="admin01";

    @Test void adminIsNotTeacherOrStudent() throws Exception {
        String admin=login(OFFICE);
        assertThat(ok(getReq("/api/me",admin)).path("role").asText()).isEqualTo("ADMIN");
        expect(403,getReq("/api/student/courses",admin));
        expect(403,getReq("/api/teacher/gradebook",admin));
        expect(403,getReq(API+"/directory",teacherToken()));
        expect(403,getReq(API+"/directory",studentToken()));
        expect(401,getReq(API+"/overview",null));
        assertThat(ok(getReq(API+"/overview",admin)).path("staff").size()).isPositive();
        assertThat(ok(getReq(API+"/overview",teacherToken())).has("staff")).isFalse();
        assertThat(ok(getReq(API+"/overview",studentToken())).has("exceptions")).isFalse();
    }

    @Test void adminSecurityUsesTheOfficeAccountAndRevokesStaleSessions() throws Exception {
        String first=login(OFFICE), second=login(OFFICE);
        ok(postReq("/api/auth/sessions/revoke-others",second,"{}"));
        expect(401,getReq("/api/me",first));
        ok(putReq("/api/auth/password",second,"""
                {"currentPassword":"123456","newPassword":"test-office-update-21"}
                """));
        expect(401,getReq("/api/me",second));
        expect(401,postReq("/api/auth/login",null,"""
                {"loginName":"admin01","password":"123456"}
                """));
        ok(postReq("/api/auth/login",null,"""
                {"loginName":"admin01","password":"test-office-update-21"}
                """));
    }

    @Test void adminCanCreateStudentWithoutTakingAnExistingStaffLogin() throws Exception {
        String admin=login(OFFICE);
        ok(getReq("/api/classes",admin));
        expect(403,getReq("/api/classes",studentToken()));
        ok(postReq(API+"/teachers",admin,"""
                {"login":"s2026010197","name":"林老师","department":"信息系"}
                """));
        String student="""
                {"name":"陈同学","sno":"2026010197","classId":"cls_01"}
                """;
        var body=expect(201,postReq("/api/student-accounts",admin,student));
        assertThat(body.path("account").path("loginName").asText()).isEqualTo("s2026010197-2");
        expect(403,postReq("/api/student-accounts",studentToken(),student));
    }

    @Test void disableRevokesSessionsAndRequiresHandoff() throws Exception {
        String admin=login(OFFICE);
        String create="{\"login\":\"newteacher\",\"name\":\"新教师\",\"department\":\"计算机系\"}";
        expect(403,postReq(API+"/teachers",teacherToken(),create));
        var person=ok(postReq(API+"/teachers",admin,create));
        expect(409,postReq(API+"/teachers",admin,create));
        String old=login("newteacher");
        String path=API+"/teachers/"+person.get("teacherId").asText()+"/state";
        ok(putReq(path,admin,"{\"enabled\":false}"));
        expect(401,getReq("/api/me",old));
        expect(401,postReq("/api/auth/login",null,"{\"loginName\":\"newteacher\",\"password\":\"123456\"}"));
        expect(409,putReq(API+"/teachers/t_01/state",admin,"{\"enabled\":false}"));
        ok(putReq(path,admin,"{\"enabled\":true}"));
        expect(401,getReq("/api/me",old));
        login("newteacher");
    }

    @Test void sameCatalogCodeCanReopenWithoutCopyingGrades() throws Exception {
        String admin=login(OFFICE);
        String term="{\"title\":\"春季学期\",\"start\":\"2027-02-01\",\"end\":\"2027-06-30\"}";
        expect(400,postReq(API+"/terms",admin,term.replace("2027-06","2026-06")));
        var id=ok(postReq(API+"/terms",admin,term)).path("termId").asText();
        expect(409,postReq(API+"/terms",admin,term));
        String opening="""
                {"teacherId":"t_01","code":"DB-201","name":"数据库应用","termId":"%s","capacity":45,"credits":3}
                """.formatted(id);
        var course=ok(postReq(API+"/offerings",admin,opening)).path("courseId").asText();
        expect(409,postReq(API+"/offerings",admin,opening));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id=?",Integer.class,course)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_offering WHERE subject_code='DB-201'",Integer.class)).isEqualTo(2);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM score WHERE scoresheet_id='sh_03a'",Integer.class)).isEqualTo(3);
    }

    @Test void handoffChangesAccessAndPreservesHistoryAndMailPrivacy() throws Exception {
        String admin=login(OFFICE), first=teacherToken(), second=teacher2Token();
        String path="/api/teacher/courses/crs_01/scoresheets/grp_01a";
        ok(getReq(path, first));
        expect(403,getReq(path,second));
        ok(postReq(API+"/courses/crs_01/handoff",admin,"{\"from\":\"t_01\",\"to\":\"t_02\"}"));
        expect(403,putReq(path,first,"{\"scores\":[],\"version\":7}"));
        ok(getReq(path,second));
        var notice=ok(getReq(API+"/overview",second)).path("notices").get(0);
        String read=API+"/notices/"+notice.path("notice_id").asText()+"/read";
        expect(404,postReq(read,first,"{}"));
        ok(postReq(read,second,"{}"));
        assertThat(ok(getReq(API+"/overview",second)).path("notices").get(0).path("seen_at").isNull()).isFalse();
    }

    @Test void memberPreviewAndWritesAgreeAboutFinalizedGroups() throws Exception {
        String t=teacherToken(), path="/api/teacher/courses/crs_03/members";
        for (boolean preview : new boolean[]{true,false}) {
            var x=expect(409,postReq(path+":bulk",t,"{\"classId\":\"cls_01\",\"dryRun\":"+preview+"}"));
            assertThat(x.path("error").asText()).isEqualTo("SHEET_LOCKED");
        }
        expect(409,postReq(path,t,"{\"studentId\":\"stu_0102\"}"));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id='crs_03'",Integer.class)).isEqualTo(3);
    }

    @Test void rosterChangeRecordedAndStaleTransferRejected() throws Exception {
        String a=login(OFFICE);
        ok(putReq(API+"/programs/cls_02",a,"{\"major\":\"软件\",\"faculty\":\"信息系\",\"year\":2026}"));
        String transfer="{\"classId\":\"cls_02\",\"expectedClassId\":\"cls_01\",\"reason\":\"学生申请\"}";
        ok(postReq(API+"/students/stu_0101/transfer",a,transfer));
        expect(409,postReq(API+"/students/stu_0101/transfer",a,transfer));
        var roster=ok(getReq(API+"/directory?q=2026010101",a));
        assertThat(roster.path("students").get(0).path("class_id").asText()).isEqualTo("cls_02");
        var history=ok(getReq(API+"/history?kind=transfers&q=2026010101",a));
        assertThat(history.path("total").asInt()).isOne();
        assertThat(history.at("/rows/0/reason").asText()).isEqualTo("学生申请");
        assertThat(jdbc.queryForObject("SELECT joined_class_id FROM course_member WHERE course_id='crs_03' AND student_id='stu_0101'", String.class)).isEqualTo("cls_01");
    }
}
