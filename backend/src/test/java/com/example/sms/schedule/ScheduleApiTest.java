package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class ScheduleApiTest extends ApiTestSupport {
    private static final String BASE = "/api/schedule";
    private static final String SESSIONS = BASE + "/sessions";
    private static final String ENROLL = BASE + "/enroll/";
    private static final String MEMBERS = "/api/teacher/courses/sc4/members";
    private String teacher;
    private String student;

    @BeforeEach
    void setup() throws Exception {
        teacher = teacherToken();
        student = studentToken();
        jdbc.update("INSERT INTO campus_term VALUES ('testing','排课测试','2024-01-01','2099-12-31')");
        for (int i = 1; i <= 5; i++) {
            jdbc.update("""
                    INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                    VALUES (?,?,?,?,CURRENT_TIMESTAMP)
                    """, "sc" + i, "SC-" + i, "课程" + i, i == 5 ? "t_02" : "t_01");
            jdbc.update("INSERT INTO campus_offering VALUES (?, 'testing', ?, 2, ?)", "sc" + i, "SC-" + i, i == 4 ? 1 : 20);
        }
        jdbc.update("INSERT INTO campus_room VALUES ('rm1','实验室甲',50), ('rm2','实验室乙',1)");
        for (String course : List.of("sc1","sc2","sc5")) {
            ok(postReq("/api/teacher/courses/" + course + "/members", course.equals("sc5") ? teacher2Token() : teacher,
                    "{\"studentId\":\"stu_0101\"}"));
        }
        ok(postReq("/api/teacher/courses/sc1/members", teacher, "{\"studentId\":\"stu_0102\"}"));
    }

    private String slot(int c, int room, int day) {
        return """
                {"courseId":"sc%d","roomId":"rm%d","date":"2030-03-%02d","start":"09:00","end":"11:00"}
                """.formatted(c, room, day).strip();
    }

    private String batch(String kind, boolean preview, String... rows) {
        return "{\"kind\":\"" + kind + "\",\"preview\":" + preview + ",\"rows\":[" + String.join(",", rows) + "]}";
    }

    private String create(int course, int day) throws Exception {
        return ok(postReq(SESSIONS, teacher, batch("CLASS", false, slot(course,1,day)))).at("/saved/0").asText();
    }

    @Test
    void attendanceKeepsUnmarkedAndLeaveDistinctAndRemembersMakeup() throws Exception {
        String id = create(1,1);
        String path = BASE + "/attendance/" + id;
        assertThat(ok(getReq(path, student)).get("students").size()).isEqualTo(1);
        expect(403, getReq(path, teacher2Token()));
        expect(403, getReq(path, login("s2026010103")));
        String leave = action("LEAVE", "stu_0101", "", "参加技能竞赛", 1);
        expect(403, postReq(path, student, leave.replace("0101", "0102")));
        assertThat(ok(postReq(path, student, leave)).at("/students/0/leaveStatus").asText()).isEqualTo("PENDING");
        String approve = action("APPROVE", "stu_0101", "", "", 2);
        expect(403, postReq(path, student, approve));
        JsonNode roster = ok(postReq(path, teacher, approve));
        assertThat(roster.at("/students/0/mark").asText()).isEqualTo("LEAVE");
        assertThat(roster.at("/students/1/mark").asText()).isEqualTo("UNMARKED");
        expect(409, postReq(path, teacher, approve));
        expect(409, postReq(path, teacher, action("MARK","stu_0101","ABSENT","",3)));
        ok(postReq(path, teacher, action("MARK","stu_0102","ABSENT","",1)));
        expect(400, postReq(path, teacher, action("MARK","stu_0102","PRESENT","",2)));
        roster = ok(postReq(path, teacher, action("MARK","stu_0102","PRESENT","现场签到单",2)));
        assertThat(roster.at("/changes/0/oldMark").asText()).isEqualTo("ABSENT");
        assertThat(roster.at("/changes/0/reason").asText()).isEqualTo("现场签到单");
        assertThat(ok(getReq(path, student)).get("changes").size()).isZero();
        ok(deleteReq("/api/teacher/courses/sc1/members/stu_0102", teacher));
        ok(postReq("/api/teacher/courses/sc1/members", teacher, "{\"studentId\":\"stu_0103\"}"));
        JsonNode frozen = ok(getReq(path, teacher)).get("students");
        assertThat(frozen.size()).isEqualTo(2);
        assertThat(frozen.at("/1/studentId").asText()).isEqualTo("stu_0102");
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1,1,2) + ",\"version\":1}"));
    }

    private String action(String type, String id, String mark, String reason, int version) throws Exception {
        return om.writeValueAsString(Map.of("action", type, "studentId", id, "mark", mark, "reason", reason,
                "version", version, "sessionVersion", 1));
    }

    @Test
    void batchReportsBothSidesAndOnlyMovesOneOccurrence() throws Exception {
        String first = create(1,1);
        String second = create(1,8);
        expect(403, postReq(SESSIONS, student, batch("EXAM",false,slot(1,1,2))));
        expect(403, postReq(SESSIONS, teacher, batch("EXAM",true,slot(5,1,2))));
        String other = teacher2Token();
        assertThat(ok(getReq(BASE, other)).toString()).doesNotContain(first);
        String preview = batch("EXAM",true,slot(1,2,1),slot(2,1,1),slot(2,1,1));
        JsonNode clashes = ok(postReq(SESSIONS, teacher, preview)).get("conflicts");
        assertThat(clashes.toString()).contains("教室容量不足", "教师时间冲突", "同一教学班", "同一教室",
                "名学生时间冲突", "第 3 行", "第 2 行", "SC-1");
        expect(409, postReq(SESSIONS, teacher, preview.replace("true", "false")));
        String restricted = expect(409, postReq(SESSIONS, other, batch("CLASS",false,slot(5,2,1)))).toString();
        assertThat(restricted).contains("名学生时间冲突").doesNotContain("SC-1", "张伟");
        String change = "{\"slot\":" + slot(1,1,2) + ",\"version\":1}";
        expect(403, putReq(SESSIONS + "/" + first, other, change));
        ok(putReq(SESSIONS + "/" + first, teacher, change));
        expect(409, putReq(SESSIONS + "/" + first, teacher, change));
        assertThat(jdbc.queryForObject("SELECT session_date FROM campus_session WHERE session_id=?",String.class,second))
                .isEqualTo("2030-03-08");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id LIKE 'sc%'", Integer.class)).isEqualTo(2);
    }

    @Test
    void duplicateApplicationKeepsPositionAndTeacherCannotOverfillOrJumpQueue() throws Exception {
        String second = login("s2026010102");
        String third = login("s2026010103");
        String path = ENROLL + "sc4";
        expect(403, postReq(path, teacher,"{}"));
        assertThat(ok(postReq(path,student,"{}")).get("status").asText()).isEqualTo("ENROLLED");
        ok(postReq(path,student,"{}"));
        ok(postReq(path,second,"{}"));
        ok(postReq(path,third,"{}"));
        ok(postReq(path,second,"{}"));
        assertThat(ok(getReq(BASE + "/enroll",second)).toString()).contains("\"position\":1");
        expect(409, postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0104\"}"));
        expect(409, postReq(MEMBERS + "/bulk",teacher,"{\"classId\":\"cls_02\",\"dryRun\":true}"));
        ok(deleteReq(path,student));
        assertThat(enrolled()).isEqualTo("stu_0102");
        expect(409, deleteReq(BASE + "/waitlist/sc4",second));
        ok(deleteReq(MEMBERS + "/stu_0102",teacher));
        assertThat(enrolled()).isEqualTo("stu_0103");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='sc4'",Integer.class)).isZero();
    }

    @Test
    void promotionRechecksCrossCourseTimingAndSkipsConflicts() throws Exception {
        String path = ENROLL + "sc4";
        ok(postReq(path,login("s2026010103"),"{}"));
        ok(postReq(path,student,"{}"));
        ok(postReq(path,login("s2026010104"),"{}"));
        create(4,1);
        ok(postReq(SESSIONS, teacher2Token(),batch("EXAM",false,slot(5,2,1))));
        ok(deleteReq(MEMBERS + "/stu_0103",teacher));
        assertThat(enrolled()).isEqualTo("stu_0104");
        assertThat(ok(getReq(BASE + "/enroll",student)).toString()).contains("考试时间冲突");
        expect(409,postReq(path,student,"{}"));
    }

    @Test
    void adminCanMoveToALargerRoomAndRestoreSeatsWhileStudentsCanCancelWaiting() throws Exception {
        String admin = login("admin01");
        String id = ok(postReq(SESSIONS,admin,batch("EXAM",false,slot(3,2,4)))).at("/saved/0").asText();
        String path = ENROLL+"sc3";
        String second = login("s2026010102");
        String third = login("s2026010103");
        ok(postReq(path,student,"{}"));
        assertThat(ok(postReq(path,second,"{}")).get("status").asText()).isEqualTo("WAITING");
        ok(postReq(path,third,"{}"));
        ok(deleteReq(BASE+"/waitlist/sc3",third));
        expect(403,postReq(BASE+"/waitlist/sc3",third,"{}"));
        ok(putReq(SESSIONS+"/"+id,admin,"{\"slot\":"+slot(3,1,4)+",\"version\":1}"));
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id='sc3'",String.class))
                .containsExactlyInAnyOrder("stu_0101","stu_0102");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='sc3'",Integer.class))
                .isZero();
        expect(400,postReq(SESSIONS,admin,batch("EXAM",false,slot(3,1,3).replace("2030","2100"))));
        expect(403,postReq(BASE+"/rooms",student,"{\"name\":\"图书馆\",\"capacity\":22}"));
    }

    @Test
    void partialPracticeMarksSurviveAttemptedWithdrawal() throws Exception {
        jdbc.update("""
                INSERT INTO result_component(scoresheet_id,student_id,exam_state,practice_score)
                SELECT scoresheet_id,'stu_0101','REGULAR',0 FROM scoresheet WHERE course_id='sc1'
                """);
        assertThat(expect(409,deleteReq(ENROLL+"sc1",student)).get("error").asText()).isEqualTo("HAS_COMPONENTS");
        assertThat(jdbc.queryForObject("""
                SELECT COUNT(*) FROM result_component g JOIN scoresheet s ON s.scoresheet_id=g.scoresheet_id
                WHERE s.course_id='sc1' AND g.practice_score=0
                """,Integer.class)).isOne();
    }

    @Test
    void cannotSelfEnrollInLockedGroupOrWithdrawPublishedOrDraftMarks() throws Exception {
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE course_id='sc1'");
        expect(409,postReq(ENROLL+"sc1",login("s2026010103"),"{}"));
        expect(409,deleteReq(ENROLL+"sc1",student));
        jdbc.update("""
                INSERT INTO score SELECT scoresheet_id,'stu_0101',0,CURRENT_TIMESTAMP FROM scoresheet
                WHERE course_id='sc2'
                """);
        var rejected = expect(409,deleteReq(ENROLL+"sc2",student));
        assertThat(rejected.get("error").asText()).isEqualTo("HAS_DRAFT_SCORE");
        assertThat(rejected.has("existingScore")).isFalse();
        expect(404,postReq(ENROLL+"unknown",student,"{}"));
    }

    private String enrolled() {
        return jdbc.queryForObject("SELECT student_id FROM course_member WHERE course_id='sc4'",String.class);
    }
}
