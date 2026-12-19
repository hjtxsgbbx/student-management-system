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
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?, 'testing', ?, 2, ?)", "sc" + i, "SC-" + i, i == 4 ? 1 : 20);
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
    void alternativesKeepNearestAndSpreadAcrossTheWholeWindow() throws Exception {
        String original = slot(1,1,1).replace("11:00","10:30");
        String second = original.replace("03-01","03-08");
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, second)));
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher,
                "{\"slot\":" + original + ",\"weeks\":2}"));
        assertThat(plan.path("availableStarts").asInt()).isEqualTo(14);
        assertThat(plan.at("/conflictWeeks/0").asInt()).isEqualTo(2);
        assertThat(plan.at("/choices/2/shiftMinutes").asInt()).isEqualTo(105);
        assertThat(plan.at("/spread/0")).isEqualTo(plan.at("/choices/0"));
        assertThat(plan.at("/spread/1/shiftMinutes").asInt()).isEqualTo(-90);
        assertThat(plan.at("/spread/2/shiftMinutes").asInt()).isEqualTo(180);
        assertThat(plan.path("sameRoom")).isEqualTo(plan.path("choices"));
        assertThat(plan.path("roomTooSmall").asBoolean()).isFalse();
    }

    @Test
    void originalRoomTimelineListsEachBlockedWeekOnceAndAllowsTouchingIntervals() throws Exception {
        // Another teacher's exam blocks only the room in week 1. In week 2 the instructor
        // is busy in a different room and the requested room is occupied as well.
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5,1,1), slot(5,1,8))));
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, slot(3,2,8))));
        String query = "{\"slot\":" + slot(3,1,1) + ",\"weeks\":3}";
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher, query));
        JsonNode rows = plan.path("roomTimeline");
        assertThat(rows.size()).isEqualTo(25);
        assertThat(rows.at("/4/start").asText()).startsWith("07:00");
        assertThat(rows.at("/4/end").asText()).startsWith("09:00");
        assertThat(rows.get(4).get("conflictWeeks")).isEmpty();
        assertThat(rows.at("/5/conflictWeeks").toString()).isEqualTo("[1,2]");
        assertThat(rows.get(12).get("conflictWeeks")).isEqualTo(plan.get("conflictWeeks"));
        assertThat(rows.at("/19/conflictWeeks").toString()).isEqualTo("[1,2]");
        assertThat(rows.get(20).get("conflictWeeks")).isEmpty();
        assertThat(rows.toString()).doesNotContain("SC-5", "stu_", "teacher", "sessionId");
    }

    @Test
    void suggestionsCoverEveryWeekAndSaveRechecksNewBookings() throws Exception {
        String path = BASE + "/suggestions";
        String request = "{\"slot\":" + slot(1, 2, 1) + ",\"weeks\":2}";
        // A different teacher's exam overlaps only the second week for a shared student.
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5, 2, 8))));
        expect(403, postReq(path, student, request));
        expect(403, postReq(path, teacher2Token(), request));
        expect(400, postReq(path, teacher, request.replace("\"weeks\":2", "\"weeks\":53")));
        JsonNode result = ok(postReq(path, teacher, request));
        assertThat(result.get("sameRoom")).isEmpty();
        assertThat(result.get("roomTimeline")).isEmpty();
        assertThat(result.path("roomTooSmall").asBoolean()).isTrue();
        assertThat(result.at("/choices/0/roomId").asText()).isEqualTo("rm1");
        assertThat(result.at("/choices/0/start").asText()).startsWith("11:00");
        assertThat(result.at("/choices/0/end").asText()).startsWith("13:00");
        assertThat(result.at("/choices/0/shiftMinutes").asInt()).isEqualTo(120);
        assertThat(result.at("/choices/1/start").asText()).startsWith("07:00");
        String first = slot(1,1,1).replace("11:00","13:00").replace("09:00","11:00");
        String second = first.replace("03-01","03-08");
        assertThat(ok(postReq(SESSIONS, teacher, batch("CLASS",true,first,second)))
                .get("conflicts").size()).isZero();
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, second)));
        expect(409, postReq(SESSIONS, teacher, batch("CLASS",false,first,second)));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'",
                Integer.class)).isEqualTo(1);
    }

    @Test
    void roomOnlyConflictCanKeepTimeButFullDayBlockReturnsNoChoice() throws Exception {
        String path = BASE + "/suggestions";
        String request = "{\"slot\":" + slot(3,1,1) + ",\"weeks\":2}";
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5,1,8))));
        JsonNode plan = ok(postReq(path, teacher, request));
        JsonNode first = plan.at("/choices/0");
        assertThat(plan.at("/sameRoom/0/roomId").asText()).isEqualTo("rm1");
        assertThat(plan.at("/sameRoom/0/shiftMinutes").asInt()).isEqualTo(120);
        assertThat(plan.path("conflictWeeks").size()).isOne();
        assertThat(first.path("roomId").asText()).isEqualTo("rm2");
        assertThat(first.path("shiftMinutes").asInt(-1)).isZero();
        String wholeDay = slot(2,2,1).replace("09:00","00:00").replace("11:00","23:59");
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, wholeDay)));
        JsonNode blocked = ok(postReq(path, teacher, request));
        for (String mode : List.of("choices", "sameRoom", "spread")) assertThat(blocked.get(mode)).isEmpty();
        assertThat(ok(postReq(path, teacher, request.replace("2030-03-01","2099-12-20")
                .replace("09:00","00:00").replace("11:00","00:45"))).get("choices").size()).isEqualTo(3);
        expect(400, postReq(path, teacher, request.replace("2030-03-01","2099-12-31")));
    }

    @Test
    void suggestionsRespectFrozenSessionsVersionsAndBoundaries() throws Exception {
        String path = BASE + "/suggestions";
        String id = create(1,1);
        String request = "{\"slot\":" + slot(1,1,1) + ",\"sessionId\":\"" + id + "\",\"version\":1,\"weeks\":1}";
        assertThat(ok(postReq(path, teacher, request)).at("/choices/0/shiftMinutes").asInt(-1)).isZero();
        expect(409, postReq(path, teacher, request.replace("\"version\":1", "\"version\":2")));
        expect(400, postReq(path, teacher, request.replace("2030-03-01","2100-01-01")));
        expect(400, postReq(path, teacher, request.replace("09:00","11:00")));
        expect(400, postReq(path, teacher, request.replace("\"weeks\":1", "\"weeks\":2")));
        ok(postReq(BASE + "/attendance/" + id, student, action("LEAVE","stu_0101","","请假测试",1)));
        expect(409, postReq(path, teacher, request));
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
    void departureArchivesPendingLeaveBeforePromotionAndReleasesLessonForMoving() throws Exception {
        String other = login("s2026010102");
        String id = create(4, 2);
        String path = BASE + "/attendance/" + id;
        ok(postReq(ENROLL + "sc4", student, "{}"));
        ok(postReq(ENROLL + "sc4", other, "{}"));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "参加技能竞赛", 1)));
        String move = "{\"slot\":" + slot(4, 1, 3) + ",\"version\":1}";
        expect(409, putReq(SESSIONS + "/" + id, teacher, move));
        ok(deleteReq(ENROLL + "sc4", student));
        expect(403, getReq(path, student));
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("students")).hasSize(1);
        assertThat(roster.at("/students/0/studentId").asText()).isEqualTo("stu_0102");
        var cancelled = roster.at("/cancelledLeaves/0");
        assertThat(cancelled.path("status").asText()).isEqualTo("PENDING");
        assertThat(cancelled.path("cancelledBy").asText()).isEqualTo("stu_0101");
        assertThat(cancelled.path("reason").asText()).isEqualTo("参加技能竞赛");
        assertThat(ok(getReq(path, other)).path("cancelledLeaves")).isEmpty();
        var session = ok(getReq(BASE, teacher)).path("sessions").findParents("sessionId").stream()
                .filter(s -> id.equals(s.path("sessionId").asText())).findFirst().orElseThrow();
        assertThat(session.path("pending").asInt(-1)).isZero();
        assertThat(session.path("hasLeave").asBoolean(true)).isFalse();
        expect(404, postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 2)));
        ok(putReq(SESSIONS + "/" + id, teacher, move));
        assertThat(ok(getReq(path, teacher)).at("/cancelledLeaves/0/date").asText()).isEqualTo("2030-03-02");
    }

    @Test
    void rejoiningCannotReviveCancelledLeaveOrAcceptStaleActions() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        String original = action("LEAVE", "stu_0101", "", "首次申请", 1);
        String approve = action("APPROVE", "stu_0101", "", "", 2);
        ok(postReq(path, student, original));
        ok(postReq(path, teacher, approve));
        ok(deleteReq("/api/teacher/courses/sc1/members/stu_0101", teacher));
        assertThat(ok(getReq(path, teacher)).at("/cancelledLeaves/0/reviewedBy").asText()).isEqualTo("t_01");
        ok(postReq(ENROLL + "sc1", student, "{}"));
        var own = ok(getReq(path, student));
        assertThat(own.at("/students/0/mark").asText()).isEqualTo("UNMARKED");
        assertThat(own.at("/students/0/version").asInt()).isEqualTo(4);
        assertThat(own.at("/cancelledLeaves/0/status").asText()).isEqualTo("APPROVED");
        assertThat(own.toString()).doesNotContain("t_01");
        expect(409, postReq(path, student, original));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "第二次申请", 4)));
        expect(409, postReq(path, teacher, approve));
        ok(postReq(path, teacher, action("REJECT", "stu_0101", "", "", 5)));
        ok(deleteReq(ENROLL + currentRoster("sc1", student), student));
        assertThat(ok(getReq(path, teacher)).path("cancelledLeaves")).hasSize(2);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE tab_name='attendance' AND recipient='t_01'",
                Integer.class)).isEqualTo(2);
        ok(putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 3) + ",\"version\":1}"));
    }

    @Test
    void frozenLeaveRemainsOnRollAndFailedWithdrawalLeavesLiveRequestUntouched() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "比赛", 1)));
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE course_id='sc1'");
        expect(409, deleteReq(ENROLL + "sc1", student));
        jdbc.update("UPDATE scoresheet SET status='DRAFT' WHERE course_id='sc1'");
        ok(postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 2)));
        ok(postReq(path, teacher, action("MARK", "stu_0102", "PRESENT", "", 1)));
        ok(deleteReq(ENROLL + "sc1", student));
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("students")).hasSize(2);
        assertThat(roster.at("/students/0/mark").asText()).isEqualTo("LEAVE");
        assertThat(roster.path("cancelledLeaves")).isEmpty();
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 2) + ",\"version\":1}"));
    }

    @Test
    void repeatedReentryPreservesLaterRollVersionAndOtherStudentsLiveLeave() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        String other = login("s2026010102");
        ok(postReq(path, other, action("LEAVE", "stu_0102", "", "保留申请", 1)));
        for (int version : List.of(1, 3, 5)) {
            ok(postReq(path, student, action("LEAVE", "stu_0101", "", "申请" + version, version)));
            ok(deleteReq(ENROLL + currentRoster("sc1", student), student));
            ok(postReq(ENROLL + "sc1", student, "{}"));
            expect(409, postReq(path, teacher, action("REJECT", "stu_0101", "", "", version + 1)));
        }
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("cancelledLeaves")).hasSize(3);
        assertThat(roster.at("/students/0/version").asInt()).isEqualTo(7);
        assertThat(roster.at("/students/1/leaveStatus").asText()).isEqualTo("PENDING");
        assertThat(ok(getReq(path, other)).path("cancelledLeaves")).isEmpty();
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 3) + ",\"version\":1}"));
        var frozen = ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 7)));
        assertThat(frozen.at("/students/0/version").asInt()).isEqualTo(8);
        ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "现场记录", 8)));
        assertThat(ok(getReq(path, student)).path("changes")).hasSize(1);
    }

    @Test
    void catalogPagesVisibleSectionsAndLoadsOnlyRequestedPublicTimes() throws Exception {
        String catalog = BASE + "/enroll?termId=testing&size=2";
        create(3, 1);
        create(3, 2);
        var first = ok(getReq(catalog, student));
        assertThat(first.path("total").asInt()).isEqualTo(5);
        assertThat(first.path("courses")).hasSize(2);
        assertThat(first.has("rooms") || first.has("sessions")).isFalse();
        var second = ok(getReq(catalog + "&page=2", student));
        assertThat(second.at("/courses/0/courseId").asText()).isEqualTo("sc3");
        assertThat(second.at("/courses/0/sessionCount").asInt()).isEqualTo(2);
        assertThat(ok(getReq(catalog + "&page=200", student)).path("page").asInt()).isEqualTo(3);
        assertThat(ok(getReq(catalog + "&q=sc-3", student)).path("total").asInt()).isOne();
        assertThat(ok(getReq(catalog + "&q=none", student)).path("courses")).isEmpty();
        assertThat(ok(getReq(catalog, teacher)).path("total").asInt()).isEqualTo(4);
        assertThat(ok(getReq(catalog, login("admin01"))).path("total").asInt()).isEqualTo(5);
        expect(400, getReq(catalog + "&page=0", student));
        expect(400, getReq(BASE + "/enroll?size=101", student));
        String path = ENROLL + "sc3/sessions";
        var times = ok(getReq(path, student));
        assertThat(times).hasSize(2);
        assertThat(times.at("/1/date").asText()).isEqualTo("2030-03-02");
        assertThat(times.toString()).doesNotContain("pending", "rollTaken", "studentId", "leaveReason");
        expect(403, getReq(path, teacher2Token()));
        expect(404, getReq(ENROLL + "missing/sessions", student));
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
        assertThat(expect(409, deleteReq("/api/teacher/courses/sc1/members/stu_0101", teacher))
                .get("error").asText()).isEqualTo("HAS_COMPONENTS");
        assertThat(ok(getReq("/api/teacher/courses/sc1/members", teacher))
                .at("/members/0/hasComponents").asBoolean()).isTrue();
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

    @Test
    void roomNamesAreTrimmedAndCapacitiesAreBounded() throws Exception {
        String path = BASE + "/rooms";
        for (String body : List.of("{}", "{\"name\":\" \"}", "{\"name\":\"大厅\"}",
                "{\"name\":\"大厅\",\"capacity\":0}", "{\"name\":\"大厅\",\"capacity\":100001}",
                om.writeValueAsString(Map.of("name", "甲".repeat(101), "capacity", 1)))) {
            assertThat(expect(400, postReq(path, teacher, body)).path("error").asText()).isEqualTo("VALIDATION_FAILED");
        }
        String hall = "{\"name\":\"  大厅  \",\"capacity\":100000}";
        assertThat(ok(postReq(path, teacher, hall)).path("name").asText()).isEqualTo("大厅");
        assertThat(expect(409, postReq(path, teacher, hall.strip().replace("  ", ""))).path("error").asText())
                .isEqualTo("DUPLICATE_ROOM");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_room WHERE name='大厅'", Integer.class)).isOne();
    }

    @Test
    void batchRejectsMalformedRowsWithoutSavingTheValidFirstRow() throws Exception {
        String valid = slot(1, 1, 1);
        String row = slot(1, 1, 2);
        for (String field : List.of("date", "start", "end", "roomId")) {
            var incomplete = (com.fasterxml.jackson.databind.node.ObjectNode) om.readTree(row);
            incomplete.remove(field);
            expect(400, postReq(SESSIONS, teacher, batch("CLASS", false, valid, incomplete.toString())));
        }
        for (String bad : List.of("null", row.replace("2030", "2023"), row.replace("09:00", "11:30"),
                row.replace("09:00", "09:00:01"), row.replace("11:00", "11:00:01"),
                row.replace("09:00", "09:00:00.001"), row.replace("11:00", "11:00:00.001"))) {
            assertThat(expect(400, postReq(SESSIONS, teacher, batch("CLASS", false, valid, bad)))
                    .path("error").asText()).isEqualTo("VALIDATION_FAILED");
        }
        for (String body : List.of("{}", batch("UNKNOWN", false, valid), "{\"kind\":\"CLASS\"}",
                batch("CLASS", false), batch("CLASS", false, java.util.Collections.nCopies(101, valid).toArray(String[]::new)))) {
            expect(400, postReq(SESSIONS, teacher, body));
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'", Integer.class)).isZero();
    }

    @Test
    void adjacentSessionsFitInEitherOrderAndSuggestionsStayWithinOneDay() throws Exception {
        String midday = slot(1, 1, 2);
        String early = midday.replace("09:00", "07:00").replace("11:00", "09:00");
        String late = midday.replace("09:00", "11:00").replace("11:00\"}", "13:00\"}");
        assertThat(ok(postReq(SESSIONS, teacher, batch("CLASS", false, midday, late, early, slot(1, 1, 3))))
                .path("saved").size()).isEqualTo(4);
        String path = BASE + "/suggestions";
        String query = "{\"slot\":" + slot(1, 1, 1) + ",\"weeks\":2}";
        for (String body : List.of("{}", query.replace("\"weeks\":2", "\"weeks\":0"),
                query.replace("rm1", "unknown"))) {
            expect(400, postReq(path, teacher, body));
        }
        assertThat(ok(postReq(path, teacher, query)).path("conflictWeeks")).isEmpty();
        var night = ok(postReq(path, teacher, query.replace("09:00", "23:00").replace("11:00", "23:59")));
        assertThat(night.path("availableStarts").asInt()).isEqualTo(13);
        assertThat(night.path("roomTimeline").size()).isEqualTo(13);
        assertThat(night.at("/roomTimeline/12/end").asText()).startsWith("23:59");
        assertThat(night.at("/choices/1/shiftMinutes").asInt()).isEqualTo(-15);
    }

    @Test
    void moveCannotReplaceTheCourseOrOverrideRollCall() throws Exception {
        String id = create(1, 1);
        String move = "{\"slot\":" + slot(1, 1, 2) + ",\"version\":1}";
        expect(404, putReq(SESSIONS + "/unknown", teacher, move));
        expect(400, putReq(SESSIONS + "/" + id, teacher, "{}"));
        expect(400, putReq(SESSIONS + "/" + id, teacher, move.replace("sc1", "sc2")));
        ok(postReq(BASE + "/attendance/" + id, teacher, action("MARK", "stu_0101", "PRESENT", "", 1)));
        assertThat(expect(409, putReq(SESSIONS + "/" + id, teacher, move)).path("error").asText())
                .isEqualTo("ATTENDANCE_EXISTS");
        assertThat(jdbc.queryForObject("SELECT version FROM campus_session WHERE session_id=?", Integer.class, id)).isOne();
    }

    @Test
    void invalidAttendanceNeverFreezesTheLesson() throws Exception {
        String exam = ok(postReq(SESSIONS, teacher, batch("EXAM", false, slot(1, 1, 2)))).at("/saved/0").asText();
        expect(404, getReq(BASE + "/attendance/" + exam, teacher));
        String path = BASE + "/attendance/" + create(1, 1);
        String mark = action("MARK", "stu_0101", "ABSENT", "", 1);
        expect(403, postReq(path, teacher, action("LEAVE", "stu_0101", "", "事假", 1)));
        expect(404, postReq(path, teacher, mark.replace("0101", "0103")));
        expect(409, postReq(path, teacher, mark.replace("\"sessionVersion\":1", "\"sessionVersion\":2")));
        for (String invalid : List.of(mark.replace("\"MARK\"", "null"), mark.replace("MARK", "OTHER"),
                mark.replace("ABSENT", "LATE"))) {
            expect(400, postReq(path, teacher, invalid));
        }
        assertThat(ok(getReq(path, teacher)).path("rollTaken").asBoolean(true)).isFalse();
        assertThat(ok(getReq(path, student)).at("/students/0/version").asInt()).isOne();
    }

    @Test
    void rejectedLeaveAllowsRollCallButCannotBeDecidedOrRequestedTwice() throws Exception {
        String path = BASE + "/attendance/" + create(1, 1);
        expect(400, postReq(path, student, action("LEAVE", "stu_0101", "", "假".repeat(241), 1)));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "事假", 1)));
        expect(409, postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "", 2)));
        var row = ok(postReq(path, teacher, action("REJECT", "stu_0101", "", "", 2))).at("/students/0");
        assertThat(row.path("leaveStatus").asText()).isEqualTo("REJECTED");
        assertThat(row.path("mark").asText()).isEqualTo("UNMARKED");
        assertThat(expect(409, postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 3)))
                .path("error").asText()).isEqualTo("NOT_PENDING");
        expect(409, postReq(path, student, action("LEAVE", "stu_0101", "", "再请假", 3)));
        assertThat(ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "", 3)))
                .at("/students/0/mark").asText()).isEqualTo("PRESENT");
    }

    @Test
    void duplicateMarkPreservesVersionAndStudentsOnlySeeTheirOwnRedactedHistory() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 1)));
        var repeated = ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 2)));
        assertThat(repeated.at("/students/0/version").asInt()).isEqualTo(2);
        assertThat(repeated.path("changes")).isEmpty();
        expect(409, postReq(path, student, action("LEAVE", "stu_0101", "", "事假", 2)));
        var fixed = ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "补签", 2)));
        assertThat(fixed.at("/changes/0/actorId").asText()).isEqualTo("t_01");
        var own = ok(getReq(path, student));
        assertThat(own.at("/changes/0/reason").asText()).isEqualTo("补签");
        assertThat(own.at("/changes/0/actorId").asText("")).isEmpty();
        assertThat(ok(getReq(BASE, student)).toString()).contains(id).doesNotContain("stu_0102");
        assertThat(ok(getReq(BASE, login("admin01"))).toString()).contains(id, "\"rollTaken\":true");
    }

    private String enrolled() {
        return jdbc.queryForObject("SELECT student_id FROM course_member WHERE course_id='sc4'",String.class);
    }
}
