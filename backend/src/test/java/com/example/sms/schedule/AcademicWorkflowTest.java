package com.example.sms.schedule;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.LocalDate;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

class AcademicWorkflowTest extends ApiTestSupport {
    private static final String ROOT = "/api/academic";
    private static final String APPLY = ROOT + "/requests";
    private static final String JOIN = "/api/schedule/enroll/";
    private static final String REQUIRED = "/api/results/curriculum";
    private String admin, teacher, student, peer;

    @BeforeEach
    void setup() throws Exception {
        admin = login("admin01");
        teacher = teacherToken();
        student = studentToken();
        peer = login("s2026010102");
        jdbc.update("INSERT INTO campus_term VALUES ('winter','教务验收','2020-01-01','2099-12-31')");
        for (int i = 1; i <= 3; i++) {
            jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES (?,?,?,'t_01',CURRENT_TIMESTAMP)",
                    "wf"+i,"WF-"+i,"课程"+i);
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?,'winter',?,2,?)",
                    "wf"+i,"WF-"+i,i==3?1:10);
        }
    }

    private int count(String table) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM "+table, Integer.class);
    }

    private void rename() throws Exception {
        ok(putReq("/api/campus/offerings/wf1", admin, """
                {"code":"WF-NEW","name":"新课程","revision":0,"expectedTeacherId":"t_01"}
                """));
    }

    @Test
    void staleEnrollmentCannotBookEvenForAnOldClient() throws Exception {
        rename();
        expect(409, postReq(JOIN+"wf1?expectedRevision=0&expectedCode=WF-1&expectedTeacherId=t_01",student,""));
        expect(409, postReq(JOIN+"wf1",student,""));
        assertThat(count("course_member WHERE course_id='wf1'")).isZero();
        assertThat(count("campus_waitlist WHERE course_id='wf1'")).isZero();
        ok(postReq(JOIN+"wf1?expectedRevision=1&expectedCode=WF-NEW&expectedTeacherId=t_01",student,""));
        assertThat(count("course_member WHERE course_id='wf1'")).isOne();
    }

    @Test
    void staleCurriculumCannotSubstituteAnotherSubject() throws Exception {
        rename();
        expect(409,postReq(REQUIRED,admin,"""
                {"classId":"cls_01","courseId":"wf1","expectedRevision":0,"expectedCode":"WF-1"}
                """));
        expect(409,postReq(REQUIRED,admin,"{\"classId\":\"cls_01\",\"courseId\":\"wf1\"}"));
        assertThat(count("result_required WHERE subject_code='WF-NEW'")).isZero();
        ok(postReq(REQUIRED,admin,"""
                {"classId":"cls_01","courseId":"wf1","expectedRevision":1,"expectedCode":"WF-NEW"}
                """));
    }

    @Test
    void emptyClassKeepsItsProgramAndRequirements() throws Exception {
        String id = expect(201,postReq("/api/classes",teacher,"{\"name\":\"预备班\"}")).path("classId").asText();
        ok(putReq("/api/campus/programs/"+id,admin,"{\"faculty\":\"学院\",\"major\":\"艺术\",\"year\":2026}"));
        ok(postReq(REQUIRED,admin,om.writeValueAsString(Map.of("classId",id,"courseId","wf1"))));
        expect(409,deleteReq("/api/classes/"+id,teacher));
        assertThat(count("result_required WHERE class_id='"+id+"'")).isOne();
        assertThat(count("campus_program WHERE class_id='"+id+"'")).isOne();
    }

    private String request(String token, String fields) throws Exception {
        return ok(postReq(APPLY,token,"{\"reason\":\"教学安排需要核实\","+fields+"}")).get("id").asText();
    }

    private String decision(String id, String token, int version, String action, int expected) throws Exception {
        return expect(expected,postReq(APPLY+"/"+id+"/decision",token,om.writeValueAsString(
                Map.of("action",action,"version",version,"note","已查阅记录")))).path("status").asText();
    }

    private void policy() throws Exception {
        ok(putReq(ROOT+"/policies",admin,"""
                {"termId":"winter","creditLimit":2,"version":0,"allowConflict":true,"requireApproval":true}
                """));
    }

    private JsonNode preview(String course) throws Exception {
        return ok(getReq("/api/schedule/enroll?courseId="+course,student)).path("previews").path(course);
    }

    @Test
    void creditLimitAndPersonalApprovalAreEnforcedOnWriteAndPromotion() throws Exception {
        policy();
        ok(postReq(JOIN+"wf1",student,""));
        ok(postReq(JOIN+"wf3",peer,""));
        var blocked=preview("wf3");
        assertThat(blocked.path("blockedReason").asText()).contains("学分上限 2");
        assertThat(blocked.path("estimatedPosition").isNull()).isTrue();
        expect(409,postReq(JOIN+"wf2",student,""));
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='winter'",LocalDate.now().minusDays(1));
        expect(409,postReq(APPLY,student,"""
                {"kind":"CREDIT","termId":"winter","amount":4,"reason":"增加学分额度"}
                """));
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='winter'",LocalDate.now());
        String id=request(student,"\"kind\":\"CREDIT\",\"termId\":\"winter\",\"amount\":4");
        decision(id,peer,1,"APPROVE",403);
        assertThat(decision(id,admin,1,"APPROVE",200)).isEqualTo("APPROVED");
        jdbc.update("UPDATE campus_term SET ends_on='2099-12-31' WHERE term_id='winter'");
        decision(id,admin,1,"APPROVE",409);
        assertThat(preview("wf3").path("estimatedPosition").asInt()).isOne();
        ok(postReq(JOIN+"wf2",student,""));
        assertThat(preview("wf3").path("blockedReason").asText()).contains("学分上限 4");
        expect(409,postReq(JOIN+"wf3",student,""));
        ok(deleteReq(JOIN+"wf2",student));
        assertThat(ok(postReq(JOIN+"wf3",student,"")).get("status").asText()).isEqualTo("WAITING");
        ok(postReq(JOIN+"wf2",student,""));
        ok(deleteReq(JOIN+"wf3",peer));
        assertThat(count("campus_waitlist WHERE course_id='wf3' AND blocked_reason IS NOT NULL")).isOne();
    }

    @Test
    void lotteryCannotBeBypassedAndLeavesOrderedWaitlist() throws Exception {
        String lottery=ROOT+"/lotteries/wf3";
        ok(postReq(ROOT+"/lotteries",admin,"""
                {"courseId":"wf3","expectedCode":"WF-3","expectedRevision":0,"expectedTeacherId":"t_01","closesOn":"2099-01-01"}
                """));
        expect(409,postReq(JOIN+"wf3",student,""));
        for(String who : new String[]{student,peer}) ok(putReq(lottery+"/entry",who,"{\"join\":true}"));
        assertThat(count("course_member WHERE course_id='wf3'")).isZero();
        int teacherBefore=calendar("t_01");
        var before=Map.of("stu_0101",calendar("stu_0101"),"stu_0102",calendar("stu_0102"));
        expect(409,postReq(lottery+"/draw",admin,"{}"));
        ok(postReq(lottery+"/draw",admin,"{\"closeEarly\":true}"));
        expect(409,postReq(lottery+"/draw",admin,"{\"closeEarly\":true}"));
        assertThat(count("course_member WHERE course_id='wf3'")).isOne();
        assertThat(count("campus_waitlist WHERE course_id='wf3'")).isOne();
        assertThat(calendar("t_01")).isEqualTo(teacherBefore+1);
        String admitted=jdbc.queryForObject("SELECT student_id FROM course_member WHERE course_id='wf3'",String.class);
        before.forEach((id,revision)->assertThat(calendar(id)).isEqualTo(revision+(id.equals(admitted)?1:0)));
        assertThat(count("campus_notice WHERE tab_name='requests' AND recipient_role='STUDENT'")).isGreaterThanOrEqualTo(2);
    }

    private int calendar(String id) {
        return jdbc.queryForObject("""
                SELECT COALESCE(MAX(revision),0) FROM learning_signal WHERE topic='calendar' AND recipient_id=?
                """,Integer.class,id);
    }

    private void startLottery() throws Exception {
        ok(postReq(ROOT+"/lotteries",admin,"""
                {"courseId":"wf3","expectedCode":"WF-3","expectedRevision":0,"expectedTeacherId":"t_01","closesOn":"2099-01-01"}
                """));
    }

    @Test
    void blockedTicketsAndCompletedDrawsPreventStartingAnotherLotteryOnAnEmptyRoster() throws Exception {
        String catalog="/api/schedule/enroll?q=WF-3";
        String flag="/courses/0/canStartLottery";
        var initial = ok(getReq(catalog,admin));
        assertThat(initial.at(flag).asBoolean()).isTrue();
        LocalDate today = LocalDate.parse(initial.path("today").asText());
        String close = "UPDATE campus_offering SET add_closes_on=? WHERE course_id='wf3'";
        jdbc.update(close, today.minusDays(1));
        assertThat(ok(getReq(catalog,admin)).at(flag).asBoolean(true)).isFalse();
        jdbc.update(close, today);
        var deadline = ok(getReq(catalog,admin));
        assertThat(deadline.at(flag).asBoolean()).isEqualTo(deadline.path("today").asText().equals(today.toString()));
        jdbc.update("UPDATE campus_offering SET add_closes_on=NULL WHERE course_id='wf3'");
        assertThat(ok(getReq(catalog,student)).at(flag).asBoolean(true)).isFalse();
        jdbc.update("""
                INSERT INTO campus_waitlist(course_id,student_id,queued_at,blocked_reason)
                VALUES ('wf3','stu_0101',CURRENT_TIMESTAMP,'学分超限')
                """);
        var blocked=ok(getReq(catalog,admin)).at("/courses/0");
        assertThat(blocked.path("waiting").asInt(-1)).isZero();
        assertThat(blocked.path("canStartLottery").asBoolean(true)).isFalse();
        expect(409,postReq(ROOT+"/lotteries",admin,"""
                {"courseId":"wf3","expectedCode":"WF-3","expectedRevision":0,"expectedTeacherId":"t_01","closesOn":"2099-01-01"}
                """));
        jdbc.update("DELETE FROM campus_waitlist WHERE course_id='wf3'");
        startLottery();
        assertThat(ok(getReq(catalog,admin)).at(flag).asBoolean(true)).isFalse();
        ok(postReq(ROOT+"/lotteries/wf3/draw",admin,"{\"closeEarly\":true}"));
        assertThat(ok(getReq(catalog,admin)).at(flag).asBoolean(true)).isFalse();
    }

    @Test
    void sameRankAppealsIdentifyParallelSectionsForStudentsAndReviewers() throws Exception {
        var sections=Map.of("wf1","WF-1","wf2","WF-2");
        jdbc.update("UPDATE campus_offering SET subject_code='WF-1' WHERE course_id='wf2'");
        jdbc.update("UPDATE course SET name='课程1' WHERE course_id='wf2'");
        for (String id : sections.keySet()) {
            ok(postReq(ROOT+"/lotteries",admin,"""
                    {"courseId":"%s","expectedCode":"WF-1","expectedRevision":0,"expectedTeacherId":"t_01","closesOn":"2099-01-01"}
                    """.formatted(id)));
            ok(putReq(ROOT+"/lotteries/"+id+"/entry",student,"{\"join\":true}"));
        }
        for (String id : sections.keySet()) {
            ok(postReq(ROOT+"/lotteries/"+id+"/draw",admin,"{\"closeEarly\":true}"));
            request(student,"\"kind\":\"APPEAL\",\"courseId\":\""+id+"\"");
        }
        var lotteries=ok(getReq(ROOT,student)).path("lotteries");
        assertThat(lotteries.size()).isEqualTo(2);
        for (JsonNode lottery : lotteries) {
            assertThat(lottery.path("draw_rank").asInt()).isOne();
            assertThat(lottery.path("section_code").asText()).isEqualTo(sections.get(lottery.get("course_id").asText()));
        }
        var requests=ok(getReq(ROOT,admin)).path("requests");
        assertThat(requests.size()).isEqualTo(2);
        for (JsonNode appeal : requests) {
            String section=sections.get(appeal.get("course_id").asText());
            assertThat(appeal.path("summary").asText()).contains("班号 "+section,"教务验收","第 1 位");
        }
    }

    @Test
    void futurePreselectionShowsOpeningAndCannotBeEnteredOrDrawnEarly() throws Exception {
        LocalDate tomorrow=LocalDate.now().plusDays(1);
        jdbc.update("UPDATE campus_offering SET add_opens_on=? WHERE course_id='wf3'",tomorrow);
        startLottery();
        var desk=ok(getReq(ROOT,student));
        assertThat(desk.path("today").asText()).isEqualTo(tomorrow.minusDays(1).toString());
        assertThat(desk.path("localTime").asText()).matches("[0-9]{2}:[0-9]{2}.*");
        var lottery=desk.at("/lotteries/0");
        assertThat(lottery.path("add_opens_on").asText()).startsWith(tomorrow.toString());
        assertThat(lottery.path("can_enter").asBoolean(true)).isFalse();
        String path=ROOT+"/lotteries/wf3";
        expect(409,putReq(path+"/entry",student,"{\"join\":true}"));
        expect(409,postReq(path+"/draw",admin,"{\"closeEarly\":true}"));
        jdbc.update("UPDATE campus_offering SET add_opens_on=? WHERE course_id='wf3'", LocalDate.now());
        assertThat(ok(getReq(ROOT,student)).at("/lotteries/0/can_enter").asBoolean()).isTrue();
        ok(putReq(path+"/entry",student,"{\"join\":true}"));
    }

    @Test
    void undrawnLotteryReleasesHandoffOnlyAfterTermAndPreservesApplications() throws Exception {
        startLottery();
        String path=ROOT+"/lotteries/wf3";
        ok(putReq(path+"/entry",student,"{\"join\":true}"));
        jdbc.update("UPDATE academic_lottery SET closes_on=? WHERE course_id='wf3'",LocalDate.now().minusDays(2));
        String handoff="/api/campus/courses/wf3/handoff";
        String transfer="{\"from\":\"t_01\",\"to\":\"t_02\"}";
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='winter'",LocalDate.now());
        expect(409,postReq(handoff,admin,transfer));
        jdbc.update("UPDATE campus_term SET ends_on=? WHERE term_id='winter'",LocalDate.now().minusDays(1));
        var lottery=ok(getReq(ROOT,admin)).at("/lotteries/0");
        assertThat(lottery.path("expired").asBoolean()).isTrue();
        assertThat(lottery.path("can_enter").asBoolean(true)).isFalse();
        expect(409,postReq(path+"/draw",admin,"{\"closeEarly\":true}"));
        ok(postReq(handoff,admin,transfer));
        assertThat(count("academic_entry WHERE course_id='wf3' AND outcome='APPLIED' AND draw_rank IS NULL")).isOne();
        assertThat(count("academic_lottery WHERE course_id='wf3' AND drawn_at IS NULL")).isOne();
        assertThat(count("course_member WHERE course_id='wf3'")).isZero();
    }

    @Test
    void limitAppliesToTeacherAddsAndCohortOverride() throws Exception {
        policy();
        String second="/api/teacher/courses/wf2/members";
        ok(postReq(JOIN+"wf1",student,""));
        expect(409,postReq(second,teacher,"{\"studentId\":\"stu_0101\"}"));
        String override="""
                {"termId":"winter","classId":"cls_01","creditLimit":4,"version":0}
                """;
        expect(403,putReq(ROOT+"/policies",teacher,override));
        ok(putReq(ROOT+"/policies",admin,override));
        expect(409,putReq(ROOT+"/policies",admin,override));
        assertThat(preview("wf2").path("blockedReason").isNull()).isTrue();
        ok(postReq(second,teacher,"{\"studentId\":\"stu_0101\"}"));
        assertThat(count("course_member WHERE course_id='wf2'")).isOne();
    }

    @Test
    void sameTermSwitchAtLimitDoesNotChargeTwiceAndOtherStudentsKeepTheirCaps() throws Exception {
        policy();
        jdbc.update("UPDATE campus_offering SET subject_code='WF-1' WHERE course_id='wf2'");
        jdbc.update("UPDATE course SET owner_teacher_id='t_02', name='课程1' WHERE course_id='wf2'");
        ok(postReq(JOIN+"wf1",student,""));
        ok(postReq(JOIN+"wf1",peer,""));
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('parallel-exam','wf1','rm_a','EXAM','2099-01-10','08:00','09:00')
                """);
        String defer=request(student,"\"kind\":\"DEFER\",\"sessionId\":\"parallel-exam\",\"evidence\":\"证明 A01\"");
        assertThat(preview("wf2").path("blockedReason").asText()).contains("缓考");
        assertThat(ok(getReq("/api/schedule/enroll?courseId=wf2",peer))
                .at("/previews/wf2/blockedReason").isNull()).isTrue();
        decision(defer,student,1,"WITHDRAW",200);
        assertThat(preview("wf2").path("blockedReason").isNull()).isTrue();
        String path=JOIN+"wf2?replaceCourseId=wf1&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02";
        assertThat(ok(postReq(path,student,"")).path("status").asText()).isEqualTo("SWITCHED");
        assertThat(count("course_member WHERE course_id='wf2' AND student_id='stu_0101'")).isOne();
        expect(409,postReq(JOIN+"wf3",peer,""));
    }

    @Test
    void conflictWaiverIsPersonalAndDoesNotOverrideDuplicateSubject() throws Exception {
        lesson("wf1","2030-02-14");
        jdbc.update("UPDATE course SET owner_teacher_id='t_02' WHERE course_id='wf2'");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('clash','wf2','rm_b','CLASS','2030-02-14','08:20','09:00')
                """);
        for (String u : new String[]{student,peer}) ok(postReq(JOIN+"wf1",u,""));
        String body="{\"kind\":\"CONFLICT\",\"courseId\":\"wf2\",\"reason\":\"重修\"}";
        expect(409,postReq(APPLY,student,body));
        ok(putReq(ROOT+"/policies",admin,"{\"termId\":\"winter\",\"version\":0,\"allowConflict\":true}"));
        jdbc.update("UPDATE campus_offering SET capacity=1 WHERE course_id='wf2'");
        String occupant=login("s2026010103");
        ok(postReq(JOIN+"wf2",occupant,""));
        assertThat(preview("wf2").path("estimatedPosition").isNull()).isTrue();
        String id=ok(postReq(APPLY,student,body)).get("id").asText();
        expect(409,postReq(APPLY,student,body));
        decision(id,admin,1,"APPROVE",200);
        assertThat(preview("wf2").path("estimatedPosition").asInt()).isOne();
        ok(deleteReq(JOIN+"wf2",occupant));
        expect(409,postReq(JOIN+"wf2",peer,""));
        ok(postReq(JOIN+"wf2",student,""));
        jdbc.update("UPDATE campus_offering SET subject_code='WF-1' WHERE course_id='wf3'");
        expect(409,postReq(JOIN+"wf3",student,""));
    }

    private String prepareSwitchConflict() throws Exception {
        jdbc.update("UPDATE campus_offering SET subject_code='WF-1' WHERE course_id='wf2'");
        jdbc.update("UPDATE course SET owner_teacher_id='t_02',name='课程1' WHERE course_id='wf2'");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('origin','wf1','rm_a','CLASS','2030-02-14','08:00','09:00'),
                       ('target','wf2','rm_b','CLASS','2030-02-14','08:30','09:30'),
                       ('other','wf3','rm_a','CLASS','2030-02-14','09:00','10:00')
                """);
        ok(putReq(ROOT+"/policies",admin,"""
                {"termId":"winter","creditLimit":4,"version":0,"allowConflict":true}
                """));
        ok(postReq(JOIN+"wf1",student,""));
        ok(postReq(JOIN+"wf3",student,""));
        var catalog=ok(getReq("/api/schedule/enroll?q=WF-2",student));
        assertThat(catalog.at("/previews/wf2/conflicts")).hasSize(1);
        return """
                {"kind":"CONFLICT","courseId":"wf2","replaceCourseId":"wf1","expectedSourceRosterVersion":"%s","reason":"换班"}
                """.formatted(catalog.at("/switchSources/wf2/rosterVersion").asText());
    }

    @Test
    void switchWaiverChecksBothSnapshotsBeforeCreatingARequest() throws Exception {
        String legacy=prepareSwitchConflict();
        var body=(ObjectNode)om.readTree(legacy);
        var missing=body.deepCopy();
        missing.remove("expectedSourceRosterVersion");
        assertThat(expect(409,postReq(APPLY,student,missing.toString())).path("error").asText())
                .isEqualTo("SWITCH_CHANGED");
        var stale=body.deepCopy().put("expectedSourceRosterVersion","stale");
        assertThat(expect(409,postReq(APPLY,student,stale.toString())).path("error").asText())
                .isEqualTo("SWITCH_CHANGED");
        body.put("expectedRevision",0).put("expectedCode","WF-1");
        jdbc.update("UPDATE campus_offering SET revision=revision+1 WHERE course_id='wf2'");
        for (String invalid : new String[]{legacy,body.toString(),body.deepCopy().put("expectedRevision",1)
                .put("expectedCode","WF-2").toString()}) {
            assertThat(expect(409,postReq(APPLY,student,invalid)).path("error").asText()).isEqualTo("OFFERING_CHANGED");
        }
        assertThat(count("academic_request")).isZero();
        ok(postReq(APPLY,student,body.put("expectedRevision",1).toString()));
        assertThat(count("academic_request WHERE course_id='wf2' AND session_version=1")).isOne();
    }

    @Test
    void parallelConflictWaiverCountsCreditsOnceAndKeepsOrdinaryDuplicateBlocked() throws Exception {
        String body=prepareSwitchConflict();
        expect(409,postReq(APPLY,student,body.replace("wf1","wf3")));
        String id=ok(postReq(APPLY,student,body)).get("id").asText();
        decision(id,admin,1,"APPROVE",200);
        expect(409,postReq(JOIN+"wf2",student,""));
        assertThat(count("course_member WHERE course_id='wf1'")).isOne();
        String change=JOIN+"wf2?replaceCourseId=wf1&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02";
        jdbc.update("UPDATE campus_offering SET add_closes_on=? WHERE course_id='wf2'",LocalDate.now());
        assertThat(ok(postReq(change,student,"")).path("status").asText()).isEqualTo("SWITCHED");
        assertThat(count("course_member WHERE course_id='wf1'")).isZero();
    }

    @Test
    void parallelWaiverRequiresThirdPartyConflictAndSameMembershipAtApproval() throws Exception {
        String body=prepareSwitchConflict();
        String id=ok(postReq(APPLY,student,body)).get("id").asText();
        jdbc.update("UPDATE campus_session SET session_date='2030-02-15' WHERE session_id='other'");
        decision(id,admin,1,"APPROVE",409);
        jdbc.update("UPDATE campus_session SET session_date='2030-02-14' WHERE session_id='other'");
        ok(deleteReq(JOIN+"wf1",student));
        ok(postReq(JOIN+"wf1",student,""));
        decision(id,admin,1,"APPROVE",409);
        assertThat(count("academic_request WHERE status='APPROVED'")).isZero();
    }

    @Test
    void conflictingReScheduleAndRejectedOrWithdrawnRequestsLeaveNoSideEffects() throws Exception {
        String source=lesson("wf1","2030-02-20");
        String data="""
                "kind":"MOVE","sessionId":"%s","sessionVersion":1,"slot":{"courseId":"wf1","date":"2030-02-21",
                "roomId":"rm_a","start":"08:00","end":"09:00"}
                """.formatted(source);
        String id=request(teacher,data);
        lesson("wf2","2030-02-21");
        decision(id,admin,1,"APPROVE",409);
        assertThat(count("campus_session WHERE course_id='wf1' AND session_date='2030-02-20'")).isOne();
        assertThat(count("academic_request WHERE status='OFFICE'")).isOne();
        assertThat(decision(id,admin,1,"REJECT",200)).isEqualTo("REJECTED");
        String retry=request(teacher,data);
        decision(retry,student,1,"WITHDRAW",403);
        assertThat(decision(retry,teacher,1,"WITHDRAW",200)).isEqualTo("WITHDRAWN");
        decision(retry,admin,1,"APPROVE",409);
    }

    @Test
    void lotteryRevalidatesCreditsAndAllowsAppealsAndWithdrawal() throws Exception {
        policy();
        String path=ROOT+"/lotteries/wf3";
        ok(postReq(ROOT+"/lotteries",admin,"""
                {"courseId":"wf3","expectedCode":"WF-3","expectedRevision":0,"expectedTeacherId":"t_01","closesOn":"2099-01-01"}
                """));
        expect(409,postReq("/api/teacher/courses/wf3/members",teacher,"{\"studentId\":\"stu_0101\"}"));
        for(String u : new String[]{student,student,peer}) ok(putReq(path+"/entry",u,"{\"join\":true}"));
        ok(putReq(path+"/entry",peer,"{\"join\":false}"));
        assertThat(count("academic_entry")).isOne();
        ok(putReq(path+"/entry",peer,"{\"join\":true}"));
        ok(postReq(JOIN+"wf1",student,""));
        expect(403,postReq(path+"/draw",peer,"{\"closeEarly\":true}"));
        ok(postReq(path+"/draw",admin,"{\"closeEarly\":true}"));
        expect(409,putReq(path+"/entry",peer,"{\"join\":false}"));
        assertThat(count("academic_entry WHERE student_id='stu_0101' AND outcome='INELIGIBLE'")).isOne();
        assertThat(count("course_member WHERE course_id='wf3' AND student_id='stu_0102'")).isOne();
        String id=request(student,"\"kind\":\"APPEAL\",\"courseId\":\"wf3\"");
        decision(id,admin,1,"REJECT",200);
        assertThat(count("academic_entry WHERE student_id='stu_0102' AND outcome='ENROLLED'")).isOne();
    }

    @Test
    void deferralDeadlineAndRejectionProtectOriginalMarks() throws Exception {
        jdbc.update("UPDATE campus_session SET session_date='2020-01-01' WHERE session_id='exam_01'");
        String body="""
                {"kind":"DEFER","sessionId":"exam_01","reason":"病假","evidence":"证明 303"}
                """;
        expect(409,postReq(APPLY,student,body));
        jdbc.update("UPDATE campus_session SET session_date='2030-01-01' WHERE session_id='exam_01'");
        expect(409,postReq(APPLY,peer,body));
        expect(400,postReq(APPLY,student,body.replace("证明 303","")));
        String id=ok(postReq(APPLY,student,body)).get("id").asText();
        decision(id,teacher2Token(),1,"APPROVE",403);
        decision(id,teacher,1,"REJECT",200);
        assertThat(count("result_component WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'")).isZero();
        assertThat(count("scoresheet WHERE scoresheet_id='sh_01a' AND version=6")).isOne();
    }

    private String lesson(String course, String day) throws Exception {
        return ok(postReq("/api/schedule/sessions",teacher,"""
                {"kind":"CLASS","rows":[{"courseId":"%s","date":"%s","roomId":"rm_a","start":"08:00","end":"09:00"}]}
                """.formatted(course,day))).get("saved").get(0).asText();
    }

    @Test
    void moveCancellationAndExtraClassAreEffectiveOnlyAfterApproval() throws Exception {
        String lesson=lesson("wf1","2030-01-02");
        policy();
        String slot="\"slot\":{\"courseId\":\"wf1\",\"date\":\"2030-01-03\",\"roomId\":\"rm_a\",\"start\":\"08:00\",\"end\":\"09:00\"}";
        expect(409,putReq("/api/schedule/sessions/"+lesson,teacher,"{\"version\":1,"+slot+"}"));
        String move=request(teacher,"\"kind\":\"MOVE\",\"sessionId\":\""+lesson+"\",\"sessionVersion\":1,"+slot);
        assertThat(count("campus_session WHERE course_id='wf1' AND session_date='2030-01-03'")).isZero();
        decision(move,admin,1,"APPROVE",200);
        assertThat(count("campus_session WHERE course_id='wf1' AND session_date='2030-01-03'")).isOne();
        jdbc.update("UPDATE course SET name='课程1 · 分组 → 实验' WHERE course_id='wf1'");
        String extra=request(teacher,"\"kind\":\"EXTRA\","+slot.replace("01-03","01-04"));
        decision(extra,admin,1,"APPROVE",200);
        assertThat(count("campus_session WHERE course_id='wf1'")).isEqualTo(2);
        String cancel=request(teacher,"\"kind\":\"CANCEL\",\"sessionId\":\""+lesson+"\",\"sessionVersion\":2");
        decision(cancel,admin,1,"APPROVE",200);
        assertThat(count("campus_session WHERE course_id='wf1'")).isOne();
        checkApprovedPages(extra);
    }

    @Test
    void approvedNamesKeepSupplementaryCharactersAcrossRenames() throws Exception {
        String original="𠮷".repeat(99)+"甲", current="𠮷".repeat(99)+"乙";
        jdbc.update("UPDATE course SET name=? WHERE course_id='wf1'",original);
        String id=request(teacher,"\"kind\":\"EXTRA\",\"slot\":{\"courseId\":\"wf1\",\"date\":\"2030-01-04\","
                +"\"roomId\":\"rm_a\",\"start\":\"08:00\",\"end\":\"09:00\"}");
        decision(id,admin,1,"APPROVE",200);
        jdbc.update("UPDATE course SET name=? WHERE course_id='wf1'",current);
        String query=ROOT+"?approvedQuery=";
        for (String name : new String[]{original,current}) {
            JsonNode result=ok(getReq(query+name,admin));
            assertThat(result.at("/page/total").asInt()).isEqualTo(1);
            assertThat(result.at("/requests/0/request_id").asText()).isEqualTo(id);
            assertThat(result.at("/requests/0/submittedCourseName").asText()).isEqualTo(original);
            assertThat(result.at("/requests/0/courseName").asText()).isEqualTo(current);
        }
        String limit="𠮷".repeat(120);
        assertThat(ok(getReq(query+limit,admin)).at("/page/total").asInt()).isZero();
        expect(400,getReq(query+limit+"甲",admin));
        expect(403,getReq(query+original,teacher));
    }

    @Test
    void submittedIdentitySurvivesAmbiguousTitleButLegacyRowsStayUnlabeled() throws Exception {
        String name="数据分组 · 甲 → 2030-01-04 08:00–09:00 实验";
        jdbc.update("UPDATE course SET name=? WHERE course_id='wf1'",name);
        String id=request(teacher,"\"kind\":\"EXTRA\",\"slot\":{\"courseId\":\"wf1\",\"date\":\"2030-01-04\","
                +"\"roomId\":\"rm_a\",\"start\":\"08:00\",\"end\":\"09:00\"}");
        decision(id,admin,1,"APPROVE",200);
        jdbc.update("UPDATE course SET name='新实验',code='WF-NEW' WHERE course_id='wf1'");
        jdbc.update("UPDATE campus_offering SET subject_code='NEW' WHERE course_id='wf1'");
        String query=ROOT+"?approvedQuery=";
        for (String path : new String[]{query+"数据分组",query+"WF-1",query+"20300104",ROOT+"?requestId="+id}) {
            var row=ok(getReq(path,admin)).at("/requests/0");
            assertThat(row.path("submittedCourseName").asText()).isEqualTo(name);
            assertThat(row.path("submittedSubjectCode").asText()).isEqualTo("WF-1");
            assertThat(row.path("courseName").asText()).isEqualTo("新实验");
            assertThat(row.has("submitted_name") || row.has("submitted_code")).isFalse();
        }
        for (String term : new String[]{"\ufeff#\u00a0数据分组\u202f","#\u202fWF-1"}) {
            var matching=ok(mvc.perform(get(ROOT).param("approvedQuery",term).header("Authorization","Bearer "+admin)));
            assertThat(matching.at("/requests/0/request_id").asText()).isEqualTo(id);
        }
        expect(400,mvc.perform(get(ROOT).param("approvedQuery","#\u00a0\u202f\ufeff").header("Authorization","Bearer "+admin)));
        var mine=ok(getReq(ROOT+"?requestId="+id,teacher)).at("/requests/0");
        assertThat(mine.path("request_id").asText()).isEqualTo(id);
        assertThat(mine.has("submitted_name") || mine.has("submitted_code") || mine.has("submittedCourseName")).isFalse();
        jdbc.update("UPDATE academic_request SET submitted_name=NULL,submitted_code=NULL WHERE request_id=?",id);
        assertThat(ok(getReq(query+"数据分组",admin)).at("/page/total").asInt()).isZero();
        var legacy=ok(getReq(query+"20300104",admin)).at("/requests/0");
        assertThat(legacy.path("request_id").asText()).isEqualTo(id);
        assertThat(legacy.has("submittedCourseName")).isFalse();
        jdbc.update("UPDATE academic_request SET summary=REPLACE(summary,?,?) WHERE request_id=?",name,"旧课程",id);
        assertThat(ok(getReq(query+"旧课程",admin)).at("/requests/0/submittedCourseName").asText()).isEqualTo("旧课程");
    }

    private void checkApprovedPages(String extra) throws Exception {
        jdbc.update("UPDATE course SET name='新版实验课' WHERE course_id='wf1'");
        String query=ROOT+"?approvedQuery=";
        for (String actor:new String[]{teacher,student,peer}) {
            expect(403,getReq(query+"新版",actor));
            expect(403,getReq(query+"&requestId="+extra,actor));
        }
        expect(400,getReq(query+"新版&requestId="+extra,admin));
        expect(400,getReq(query+"新版&page=0",admin));
        for (String invalid:new String[]{"","20300229","0000-01-01","2030/01/04","x".repeat(121)})
            expect(400,getReq(query+invalid,admin));
        JsonNode old=ok(getReq(query+"分组",admin)).at("/requests/0");
        for (String field:new String[]{"reason","amount","evidence","teacher_note","proposed_slot","actor_id"})
            assertThat(old.has(field)).as(field).isFalse();
        assertThat(old.path("submittedCourseName").asText()).isEqualTo("课程1 · 分组 → 实验");
        assertThat(old.path("courseName").asText()).isEqualTo("新版实验课");
        assertThat(old.path("request_id").asText()).isEqualTo(extra);
        assertThat(ok(getReq(query+"新版",admin)).at("/requests/0")).isEqualTo(old);
        assertThat(ok(getReq(query+"20300104",admin)).at("/requests/0")).isEqualTo(old);
        assertThat(ok(getReq(query+"2030-01-04",admin)).at("/requests/0")).isEqualTo(old);
        assertThat(ok(getReq(query+"2030-01-03",admin)).at("/page/total").asInt()).isZero();
        // 501 same-time, same-name archived requests precede the actual approval. Their legacy
        // summary has no unambiguous title. The original still has to appear exactly once.
        jdbc.update("""
                INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                        teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
                SELECT LPAD(CAST(x AS VARCHAR),32,'0'),kind,actor_id,actor_role,actor_name,term_id,course_id,
                       teacher_id,proposed_slot,'存档旧格式','旧理由',status,version,'2099-01-01 10:00:00'
                FROM academic_request CROSS JOIN SYSTEM_RANGE(1,501) WHERE request_id=?
                """,extra);
        assertThat(ok(getReq(query+"分组",admin)).at("/requests/0")).isEqualTo(old);
        assertThat(ok(getReq(query+"存档",admin)).at("/page/total").asInt()).isZero();
        JsonNode first=ok(getReq(query+"新版",admin));
        String version=first.path("resultVersion").asText();
        assertThat(version).matches("[0-9a-f]{64}");
        JsonNode second=ok(getReq(query+"新版&page=2",admin));
        assertThat(second.path("resultVersion").asText()).isEqualTo(version);
        assertThat(second.at("/page/total").asInt()).isEqualTo(502);
        assertThat(second.path("requests").size()).isEqualTo(25);
        assertThat(second.at("/requests/0/request_id").asText()).isEqualTo("%032d".formatted(476));
        assertThat(second.at("/requests/0").has("submittedCourseName")).isFalse();
        JsonNode last=ok(getReq(query+"新版&page=999",admin));
        assertThat(last.at("/page/page").asInt()).isEqualTo(21);
        assertThat(last.path("requests").size()).isEqualTo(2);
        assertThat(last.at("/requests/1")).isEqualTo(old);
        assertThat(last.path("resultVersion").asText()).isEqualTo(version);

        // A new first result pushes the previous boundary onto page two. The browser must
        // be able to reject this result, even if the next change only alters an off-page title.
        jdbc.update("""
                INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                        teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
                SELECT ?,kind,actor_id,actor_role,actor_name,term_id,course_id,
                       teacher_id,proposed_slot,summary,reason,status,version,'2099-01-02 10:00:00'
                FROM academic_request WHERE request_id=?
                ""","%032d".formatted(502),extra);
        JsonNode shifted=ok(getReq(query+"新版&page=2",admin));
        assertThat(shifted.at("/requests/0")).isEqualTo(first.at("/requests/24"));
        String shiftedVersion=shifted.path("resultVersion").asText();
        assertThat(shiftedVersion).matches("[0-9a-f]{64}").isNotEqualTo(version);
        jdbc.update("UPDATE academic_request SET summary='另一份归档' WHERE request_id=?",extra);
        JsonNode retitled=ok(getReq(query+"新版&page=2",admin));
        assertThat(retitled.path("requests")).isEqualTo(shifted.path("requests"));
        assertThat(retitled.path("resultVersion")).isNotEqualTo(shifted.path("resultVersion"));
        jdbc.update("UPDATE course SET name='新版实验课二' WHERE course_id='wf1'");
        assertThat(ok(getReq(query+"新版",admin)).path("resultVersion")).isNotEqualTo(retitled.path("resultVersion"));
    }

    @Test
    void archivedLeavePreventsCancellationAtSubmissionAndAfterPendingApproval() throws Exception {
        String session=lesson("wf1","2030-01-02");
        ok(postReq(JOIN+"wf1",student,""));
        String body=om.writeValueAsString(Map.of("kind","CANCEL","sessionId",session,"sessionVersion",1,"reason","停课"));
        String id=ok(postReq(APPLY,teacher,body)).path("id").asText();
        ok(postReq("/api/schedule/attendance/"+session,student,"""
                {"action":"LEAVE","studentId":"stu_0101","reason":"参加竞赛","version":1,"sessionVersion":1}
                """));
        ok(deleteReq(JOIN+"wf1",student));
        var lesson=ok(getReq(ROOT,teacher)).at("/board/sessions").findParents("sessionId").stream()
                .filter(s->session.equals(s.path("sessionId").asText())).findFirst().orElseThrow();
        assertThat(lesson.path("hasArchivedLeave").asBoolean()).isTrue();
        assertThat(lesson.path("hasLeave").asBoolean()).isFalse();
        decision(id,admin,1,"APPROVE",409);
        decision(id,admin,1,"REJECT",200);
        assertThat(expect(409,postReq(APPLY,teacher,body)).path("error").asText()).isEqualTo("LEAVE_ARCHIVED");
        assertThat(count("campus_leave_archive WHERE session_id='"+session+"'")).isOne();
        assertThat(count("campus_session WHERE course_id='wf1'")).isOne();
    }

    @Test
    void deferralRequiresTeacherAndOfficeAndHoldsPublication() throws Exception {
        jdbc.update("UPDATE campus_term SET ends_on='2099-12-31' WHERE term_id='term_autumn'");
        jdbc.update("UPDATE campus_session SET session_date='2030-06-01' WHERE session_id='exam_01'");
        String suggestion="""
                {"sessionId":"exam_01","version":1,"weeks":1,"slot":{"courseId":"crs_01",
                 "date":"2030-06-02","roomId":"rm_a","start":"09:00","end":"11:00"}}
                """;
        ok(postReq("/api/schedule/suggestions",teacher,suggestion));
        String id=request(student,"\"kind\":\"DEFER\",\"sessionId\":\"exam_01\",\"evidence\":\"校医院证明核验码 A01\"");
        assertThat(expect(409,postReq("/api/schedule/suggestions",teacher,suggestion))
                .path("error").asText()).isEqualTo("DEFER_PENDING");
        assertThat(ok(getReq(ROOT,peer)).toString()).doesNotContain("A01");
        assertThat(ok(getReq(ROOT,teacher)).at("/requests/0/actor_sno").asText()).isEqualTo("2026010101");
        assertThat(ok(getReq(ROOT,peer)).path("requests")).isEmpty();
        String sheet="/api/teacher/courses/crs_01/scoresheets/grp_01a";
        assertThat(expect(409,postReq(sheet+"/confirm?version=6",teacher,"")).path("error").asText()).isEqualTo("DEFER_PENDING");
        decision(id,admin,1,"APPROVE",409);
        assertThat(decision(id,teacher,1,"APPROVE",200)).isEqualTo("OFFICE");
        decision(id,admin,2,"APPROVE",200);
        assertThat(count("result_component WHERE scoresheet_id='sh_01a' AND student_id='stu_0101' AND exam_state='DEFERRED'")).isOne();
        assertThat(count("score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101' AND score IS NOT NULL")).isZero();
        expect(409,putReq(sheet,teacher,"""
                {"version":7,"scores":[{"studentId":"stu_0101","score":98}]}
                """));
        ok(postReq(sheet+"/confirm?version=7",teacher,""));
        String change=ok(postReq("/api/results/changes",teacher,"""
                {"sheetId":"sh_01a","studentId":"stu_0101","version":8,"kind":"DEFERRED_EXAM","score":76,"reason":"缓考核分"}
                """)).get("id").asText();
        String path="/api/results/changes/"+change;
        var preview=ok(getReq(path+"/impact",admin));
        ok(postReq(path+"/decision",admin,om.writeValueAsString(Map.of("approve",true,"decision","已核实","preview",preview))));
        var lines=ok(getReq("/api/results/transcript",student)).get("terms").get(0).get("courses");
        assertThat(lines).anySatisfy(line->{
            assertThat(line.path("state").asText()).isEqualTo("DEFERRED_EXAM");
            assertThat(line.path("attempts").asInt()).isOne();
            assertThat(line.path("score").asInt()).isEqualTo(76);
        });
        assertThat(getReq(sheet+"/export",teacher).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8))
                .contains("76.0,及格（缓考）");
    }
}
