package com.example.sms.lessons;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class LessonFlowTest extends ApiTestSupport {
    private static final String ROOT = "/api/lessons/";
    private static final String PAGE = ROOT + "class_01";
    private static final String INDEX = ROOT + "course/crs_01";
    private String teacher;
    private String student;
    private ObjectNode lesson;

    @BeforeEach
    void prepare() throws Exception {
        teacher = teacherToken();
        student = studentToken();
        lesson = (ObjectNode) om.readTree("""
                {"goal":"完整列出全部学生","example":"阿禾选两门，林山没选。","prerequisite":"认识主键",
                 "catchUp":"前两次练习可选做","questions":[
                 {"prompt":"谁能保留林山？","a":"内连接","b":"左连接","answer":"B","explanation":"没有匹配也保留左表学生。"},
                 {"prompt":"没有人选的课也要列出，什么放左边？","a":"课程","b":"选课记录","answer":"A","explanation":"要留下每门课程。"}],
                 "assignment":"解释为什么会多一行","rubric":"说清哪张表要完整保留","dueDays":3}
                """);
    }

    private JsonNode edit(String action, int revision) throws Exception {
        return ok(putReq(PAGE, teacher, editBody(action, revision)));
    }

    private String editBody(String action, int revision) throws Exception {
        ObjectNode body = om.createObjectNode().put("revision", revision).put("sessionVersion", 1)
                .put("action", action).put("reply", "下节课先讲没有选课的同学");
        if ("DRAFT".equals(action) || "PUBLISH".equals(action)) body.set("material", lesson);
        return om.writeValueAsString(body);
    }

    private ObjectNode action(JsonNode page, String action) {
        ObjectNode body = om.createObjectNode().put("action", action);
        for (String key : new String[]{"revision","progressVersion","sessionVersion","rosterVersion"}) {
            body.set(key, page.required(key));
        }
        return body;
    }

    private JsonNode study(ObjectNode body) throws Exception {
        return ok(putReq(PAGE+"/study", student, body.toString()));
    }

    private String withChallenge(int revision, int days) throws Exception {
        var body=(ObjectNode)om.readTree(editBody("REPLY",revision));
        var task=body.putArray("followUps").addObject().put("question",1).put("days",days);
        task.putObject("challenge").put("prompt","空书架要不要留下？").put("a","留下").put("b","不留")
                .put("answer","A").put("explanation","空书架也要展示");
        return body.toString();
    }

    private ObjectNode revisit(JsonNode page,String choice) {
        return action(page,"REVISIT").put("question",1).put("choice",choice)
                .put("followVersion",page.at("/reflections/0/version").asInt());
    }

    @Test
    void aFoldNeedsAnIndependentCorrectAttemptBeforeSmoothing() throws Exception {
        edit("PUBLISH",0);
        JsonNode start=ok(getReq(PAGE,student));
        JsonNode wrong=study(action(start,"ANSWER").put("question",1).put("choice","A"));
        study(action(wrong,"FOLD").put("question",1).put("folded",true));
        ok(putReq(PAGE,teacher,withChallenge(1,0)));
        JsonNode available=ok(getReq(PAGE,student));
        assertThat(available.toString()).contains("空书架要不要留下").doesNotContain("空书架也要展示");
        assertThat(ok(getReq(PAGE,login("s2026010102"))).toString()).doesNotContain("空书架");
        ObjectNode first=revisit(available,"B");
        JsonNode failed=study(first);
        expect(409,putReq(PAGE+"/study",student,first.toString()));
        assertThat(failed.toString()).contains("空书架也要展示");
        expect(409,putReq(PAGE+"/study",student,revisit(failed,"A").put("action","SMOOTH").toString()));
        expect(409,putReq(PAGE,teacher,withChallenge(2,0).replace("空书架要不要留下","新问题")));
        JsonNode fixed=study(revisit(failed,"A"));
        assertThat(fixed.at("/answers/0/folded").asBoolean()).isTrue();
        JsonNode done=study(revisit(fixed,"A").put("action","SMOOTH"));
        assertThat(done.at("/answers/0/folded").asBoolean()).isFalse();
        assertThat(done.at("/reflections/0/tries").asInt()).isEqualTo(2);
        assertThat(done.at("/reflections/0/smoothedAt").isTextual()).isTrue();
        expect(409,putReq(PAGE+"/study",student,action(done,"FOLD").put("question",1).put("folded",true).toString()));
        assertThat(ok(getReq(PAGE,student)).at("/answers/0/first").asText()).isEqualTo("A");
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_01a'",Integer.class)).isEqualTo(6);
        assertThat(ok(getReq(ROOT+"growth/archive",student)).toString()).contains("完整列出全部学生","下节课先讲","smoothedAt");
    }

    @Test
    void postponedQuestionsAreHiddenAndOlderChallengesCannotBeSubmitted() throws Exception {
        edit("PUBLISH",0);
        study(action(ok(getReq(PAGE,student)),"FOLD").put("question",1).put("folded",true));
        ok(putReq(PAGE,teacher,withChallenge(1,2)));
        JsonNode locked=ok(getReq(PAGE,student));
        assertThat(locked.at("/reflections/0/opensAt").isTextual()).isTrue();
        assertThat(locked.toString()).doesNotContain("空书架");
        expect(409,putReq(PAGE+"/study",student,revisit(locked,"A").toString()));
        ok(putReq(PAGE,teacher,withChallenge(2,0)));
        JsonNode live=ok(getReq(PAGE,student));
        expect(409,putReq(PAGE+"/study",student,revisit(locked,"A").toString()));
        assertThat(live.toString()).contains("空书架要不要留下");
        ok(putReq(PAGE,teacher,editBody("REPLY",3).replace("下节课先讲没有选课的同学","")));
        expect(409,putReq(PAGE+"/study",student,revisit(live,"A").toString()));
        assertThat(ok(getReq(PAGE,student)).toString()).doesNotContain("空书架");
    }

    @Test
    void growthFollowsTheTermAndCurrentEnrollmentWithoutLeakingDrafts() throws Exception {
        String url=ROOT+"growth/archive";
        expect(403,getReq(url,teacher));
        edit("PUBLISH",0);
        JsonNode s=study(action(ok(getReq(PAGE,student)),"ANSWER").put("question",1).put("choice","A"));
        s=study(action(s,"ANSWER").put("question",1).put("choice","B"));
        study(action(s,"SAVE_WORK").put("text","私密草稿"));
        JsonNode archive=ok(getReq(url,student));
        assertThat(archive.at("/terms/0/id").asText()).isEqualTo("term_autumn");
        assertThat(archive.at("/entries/0/questions/0/first").asText()).isEqualTo("A");
        assertThat(archive.at("/entries/0/questions/0/correct").asBoolean()).isTrue();
        assertThat(archive.at("/entries/0/questions/0/firstAt").isTextual()).isTrue();
        assertThat(archive.toString()).doesNotContain("私密草稿","要留下每门","没有匹配也保留");
        assertThat(ok(getReq(url+"?term=other",student)).path("entries")).isEmpty();
        assertThat(ok(getReq(url,login("s2026010102"))).path("entries")).isEmpty();
        edit("WITHDRAW",1);
        assertThat(ok(getReq(url,student)).path("entries")).isEmpty();
        edit("PUBLISH",2);
        ok(deleteReq("/api/teacher/courses/crs_01/members/stu_0101?expectedRosterVersion=0",teacher));
        assertThat(ok(getReq(url,student)).path("entries")).isEmpty();
        ok(postReq("/api/teacher/courses/crs_01/members",teacher,"{\"studentId\":\"stu_0101\"}"));
        assertThat(ok(getReq(url,student)).path("entries")).isEmpty();
    }

    @Test
    void liveCursorsDistinguishPrivateProgressFromPublicChanges() throws Exception {
        String url="/api/live";
        String other=login("s2026010102");
        jdbc.update("UPDATE auth_session SET last_seen_at=1 WHERE user_id='stu_0101'");
        JsonNode initial=ok(getReq(url,student));
        ok(mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(INDEX)
                .header("Authorization","Bearer "+student).header("X-Folio-Background","1")));
        assertThat(jdbc.queryForObject("SELECT last_seen_at FROM auth_session WHERE user_id='stu_0101'",Long.class)).isEqualTo(1L);
        edit("DRAFT",0);
        assertThat(ok(getReq(url,student))).isEqualTo(initial);
        edit("PUBLISH",1);
        JsonNode published=ok(getReq(url,student));
        assertThat(published.path("lessons")).isNotEqualTo(initial.path("lessons"));
        JsonNode peer=ok(getReq(url,other));
        study(action(ok(getReq(PAGE,student)),"SAVE_WORK").put("text","不能推送正文"));
        assertThat(ok(getReq(url,other))).isEqualTo(peer);
        JsonNode own=ok(getReq(url,student));
        assertThat(own).isNotEqualTo(published);
        assertThat(own.toString()).doesNotContain("不能推送正文","stu_0101");
        assertThat(own.path("grades")).isEqualTo(initial.path("grades"));
    }

    @Test
    void revisionsProtectPublicationAndKeepDraftsAndSolutionsPrivate() throws Exception {
        assertThat(ok(getReq(INDEX, student)).path("classes")).isEmpty();
        assertThat(ok(getReq(INDEX, teacher)).path("classes")).hasSize(1);
        assertThat(edit("DRAFT",0).path("revision").asInt()).isEqualTo(1);
        JsonNode scheduled = ok(getReq(INDEX,teacher)).at("/classes/0");
        assertThat(scheduled.path("title").asText()).isEqualTo("完整列出全部学生");
        assertThat(scheduled.path("end").asText()).startsWith("10:30");
        assertThat(ok(getReq(INDEX,student)).path("classes")).isEmpty();
        expect(404,getReq(PAGE,student));
        expect(409,putReq(PAGE,teacher,editBody("PUBLISH",0)));
        edit("PUBLISH",1);
        assertThat(ok(getReq(INDEX,student)).at("/classes/0/title").asText()).isEqualTo("完整列出全部学生");
        lesson.put("goal","只给老师看的修订");
        edit("DRAFT",2);
        assertThat(ok(getReq(INDEX,student)).toString()).doesNotContain("只给老师");
        JsonNode before = ok(getReq(PAGE,student));
        assertThat(before.toString()).doesNotContain("只给老师","没有匹配也保留","要留下每门","\"answer\":\"B\"");
        assertThat(before.at("/material/goal").asText()).isEqualTo("完整列出全部学生");
        edit("WITHDRAW",3);
        expect(404,getReq(PAGE,student));
        expect(404,putReq(PAGE+"/study",student,action(before,"FOLD").put("question",1).put("folded",true).toString()));
        edit("PUBLISH",4);
        expect(409,putReq(PAGE+"/study",student,action(before,"FOLD").put("question",1).put("folded",true).toString()));
    }

    @Test
    void feedbackIsPerQuestionAndReattemptsNeverReplaceTheFirstChoiceOrAffectGrades() throws Exception {
        edit("PUBLISH",0);
        JsonNode start = ok(getReq(PAGE,student));
        ObjectNode first = action(start,"ANSWER").put("question",1).put("choice","A");
        JsonNode wrong = study(first);
        assertThat(wrong.toString()).contains("没有匹配也保留").doesNotContain("要留下每门");
        expect(409,putReq(PAGE+"/study",student,first.toString()));
        JsonNode fixed = study(action(wrong,"ANSWER").put("question",1).put("choice","B"));
        JsonNode folded = study(action(fixed,"FOLD").put("question",1).put("folded",true));
        JsonNode second = study(action(folded,"ANSWER").put("question",2).put("choice","A"));
        assertThat(second.at("/answers/0/first").asText()).isEqualTo("A");
        assertThat(second.at("/answers/0/last").asText()).isEqualTo("B");
        assertThat(second.at("/answers/0/tries").asInt()).isEqualTo(2);
        assertThat(second.at("/answers/1/last").asText()).isEqualTo("A");
        JsonNode staff = ok(getReq(PAGE,teacher));
        assertThat(staff.at("/summary/0/answered").asInt()).isEqualTo(1);
        assertThat(staff.at("/summary/0/missed").isNull()).isTrue();
        assertThat(staff.toString()).doesNotContain("stu_0101");
        edit("REPLY",1);
        JsonNode restored = ok(getReq(PAGE,student));
        assertThat(restored.path("reply").asText()).contains("下节课先讲");
        assertThat(restored.at("/answers/0/folded").asBoolean()).isTrue();
        assertThat(study(action(restored,"FOLD").put("question",1).put("folded",false))
                .at("/answers/0/folded").asBoolean()).isFalse();
        assertThat(jdbc.queryForObject("SELECT version FROM scoresheet WHERE scoresheet_id='sh_01a'",Integer.class)).isEqualTo(6);
        assertThat(jdbc.queryForObject("SELECT score FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101'",Object.class)).isNull();
        ((ObjectNode) lesson.at("/questions/0")).put("answer","A");
        expect(409,putReq(PAGE,teacher,editBody("PUBLISH",2)));
    }

    @Test
    void denyAccessAcrossRolesCoursesAndRetakenSeats() throws Exception {
        expect(403,getReq(PAGE,teacher2Token()));
        expect(403,putReq(PAGE,student,editBody("PUBLISH",0)));
        expect(404,getReq(ROOT+"exam_01",teacher));
        edit("PUBLISH",0);
        JsonNode previous = study(action(ok(getReq(PAGE,student)),"ANSWER").put("choice","B").put("question",1));
        String stale = action(previous,"FOLD").put("question",1).put("folded",true).toString();
        expect(403,getReq(PAGE+"/work",student));
        ok(deleteReq("/api/teacher/courses/crs_01/members/stu_0101?expectedRosterVersion=0",teacher));
        expect(403,getReq(PAGE,student));
        expect(403,getReq(INDEX,student));
        expect(403,putReq(PAGE+"/study",student,stale));
        ok(postReq("/api/teacher/courses/crs_01/members",teacher,"{\"studentId\":\"stu_0101\"}"));
        expect(409,putReq(PAGE+"/study",student,stale));
        JsonNode fresh = ok(getReq(PAGE,student));
        assertThat(fresh.at("/answers/0/tries").asInt()).isZero();
        assertThat(ok(getReq(PAGE,teacher)).at("/summary/0/answered").asInt()).isZero();
    }

    @Test
    void assignmentDraftReceiptReturnAndRevisionArePrivateAndAppendOnly() throws Exception {
        edit("PUBLISH",0);
        JsonNode saved = study(action(ok(getReq(PAGE,student)),"SAVE_WORK").put("text","尚未提交的内容"));
        assertThat(ok(getReq(PAGE,student)).path("assignmentDraft").asText()).isEqualTo("尚未提交的内容");
        assertThat(ok(getReq(ROOT+"growth/archive",student)).path("terms")).isEmpty();
        assertThat(ok(getReq(PAGE+"/work",teacher)).path("items")).isEmpty();
        ObjectNode body=action(saved,"SUBMIT").put("text","初稿");
        JsonNode receipt=study(body);
        assertThat(receipt.at("/work/0/turn").asInt()).isEqualTo(1);
        expect(409,putReq(PAGE+"/study",student,body.toString()));
        expect(409,putReq(PAGE+"/study",student,action(receipt,"SUBMIT").put("text","覆盖").toString()));
        JsonNode pending=ok(getReq(PAGE+"/work",teacher));
        assertThat(pending.at("/items/0/text").asText()).isEqualTo("初稿");
        assertThat(pending.toString()).doesNotContain("尚未提交");
        String reviewPath=PAGE+"/work/"+pending.at("/items/0/workId").asText();
        String feedback="{\"revision\":1,\"sessionVersion\":1,\"decision\":\"RETURNED\",\"feedback\":\"请指出左表\"}";
        expect(403,putReq(reviewPath,teacher2Token(),feedback));
        ok(putReq(reviewPath,teacher,feedback));
        expect(409,putReq(reviewPath,teacher,feedback));
        JsonNode mine=ok(getReq(PAGE,student));
        assertThat(mine.at("/work/0/feedback").asText()).isEqualTo("请指出左表");
        JsonNode revised=study(action(mine,"SUBMIT").put("text","修订稿"));
        assertThat(revised.at("/work/0/turn").asInt()).isEqualTo(2);
        assertThat(revised.at("/work/1/text").asText()).isEqualTo("初稿");
        String history=PAGE+"/work/"+revised.at("/work/0/workId").asText();
        assertThat(ok(getReq(history,teacher))).hasSize(2);
        assertThat(ok(getReq(reviewPath,teacher))).hasSize(1);
        expect(403,getReq(history,teacher2Token()));
        expect(403,getReq(history,student));
        assertThat(ok(getReq(ROOT+"growth/archive",student)).at("/entries/0/work/0/turn").asInt()).isEqualTo(2);
        assertThat(ok(getReq(PAGE,login("s2026010102"))).toString()).doesNotContain("修订稿","请指出左表");
    }

    @Test
    void scheduleChangesInvalidateStaleActionsWithoutErasingStudentWork() throws Exception {
        edit("PUBLISH",0);
        JsonNode before=study(action(ok(getReq(PAGE,student)),"FOLD").put("question",1).put("folded",true));
        jdbc.update("UPDATE campus_session SET version=version+1,session_date='2026-12-17' WHERE session_id='class_01'");
        expect(409,putReq(PAGE,teacher,editBody("WITHDRAW",1)));
        expect(409,putReq(PAGE+"/study",student,action(before,"ANSWER").put("question",1).put("choice","A").toString()));
        assertThat(ok(getReq(PAGE,student)).at("/answers/0/folded").asBoolean()).isTrue();
        jdbc.update("DELETE FROM campus_session WHERE session_id='class_01'");
        expect(404,getReq(PAGE,student));
        expect(404,getReq(PAGE,teacher));
    }

    @Test
    void firstAttemptsAndVoluntaryFlagsHaveSeparateDenominators() throws Exception {
        edit("PUBLISH",0);
        for (String name : new String[]{STUDENT,"s2026010102","s2026010103","s2026010104",
                "s2026010201","s2026010202"}) {
            student = login(name);
            boolean wrong = name.endsWith("101") || name.endsWith("102") || name.endsWith("201");
            JsonNode one = study(action(ok(getReq(PAGE,student)),"ANSWER").put("question",1)
                    .put("choice",wrong ? "A" : "B"));
            if (wrong) {
                JsonNode two = study(action(one,"ANSWER").put("question",1).put("choice","B"));
                study(action(two,"FOLD").put("question",1).put("folded",true));
            }
        }
        JsonNode report = ok(getReq(PAGE,teacher)).at("/summary/0");
        assertThat(report.path("members").asInt()).isEqualTo(8);
        assertThat(report.path("answered").asInt()).isEqualTo(6);
        assertThat(report.path("missed").asInt()).isEqualTo(3);
        assertThat(report.path("folded").asInt()).isEqualTo(3);
    }

    @Test
    void approvedLeaveHasNoReasonInLessonsAndDraftChangesDoNotBreakExistingWork() throws Exception {
        jdbc.update("""
                INSERT INTO campus_attendance(session_id,student_id,leave_status,leave_reason)
                VALUES ('class_01','stu_0101','APPROVED','绝不出现在课堂')
                """);
        edit("PUBLISH",0);
        JsonNode data = ok(getReq(INDEX,student));
        assertThat(data.at("/classes/0/leave").asBoolean()).isTrue();
        assertThat(data.toString()).doesNotContain("绝不出现在课堂");
        JsonNode before = ok(getReq(PAGE,student));
        lesson.put("goal","私有修改");
        edit("DRAFT",1);
        assertThat(study(action(before,"FOLD").put("question",2).put("folded",true))
                .at("/answers/1/folded").asBoolean()).isTrue();
        assertThat(ok(getReq(PAGE,student)).toString()).doesNotContain("私有修改");
        edit("WITHDRAW",2);
        edit("PUBLISH",3);
        assertThat(ok(getReq(PAGE,student)).at("/answers/1/folded").asBoolean()).isTrue();
        jdbc.update("UPDATE course SET owner_teacher_id='t_02' WHERE course_id='crs_01'");
        expect(403,putReq(PAGE,teacher,editBody("WITHDRAW",4)));
        assertThat(ok(getReq(PAGE,teacher2Token())).at("/live/goal").asText()).isEqualTo("私有修改");
    }

    @Test
    void aRealPromotionAndSectionSwitchUseOnlyTheCurrentTeachersGuidance() throws Exception {
        jdbc.update("INSERT INTO campus_term VALUES ('LA','补学测试','2020-01-01','2099-12-31')");
        for (String id : new String[]{"L1","L2"}) {
            jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES (?,?,?,?,CURRENT_TIMESTAMP)",
                    id,id,"实验课",id.equals("L1") ? "t_01" : "t_02");
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?,'LA','LAB',2,1)", id);
            jdbc.update("""
                    INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                    VALUES (?,?,?,'CLASS','2021-01-02','09:00','10:00')
                    """,id,id,id.equals("L1") ? "rm_a" : "rm_b");
            lesson.put("catchUp",id+"的要求");
            ok(putReq(ROOT+id,id.equals("L1") ? teacher : teacher2Token(),editBody("PUBLISH",0)));
        }
        String enroll="/api/schedule/enroll/";
        String other=login("s2026010102");
        ok(postReq(enroll+"L1",other,"{}"));
        ok(postReq(enroll+"L1",student,"{}"));
        expect(403,getReq(ROOT+"L1",student));
        ok(deleteReq(enroll+"L1",other));
        var promoted=ok(getReq(ROOT+"course/L1",student));
        assertThat(promoted.path("entry").asText()).isEqualTo("PROMOTED");
        assertThat(promoted.path("priorClasses").asInt()).isEqualTo(1);
        var seat=ok(getReq(ROOT+"L1",student)).path("rosterVersion").asText();
        ok(postReq(enroll+"L2?replaceCourseId=L1&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02"
                +"&expectedSourceRosterVersion="+seat,student,"{}"));
        expect(403,getReq(ROOT+"L1",student));
        assertThat(ok(getReq(ROOT+"course/L2",student)).path("entry").asText()).isEqualTo("SWITCHED");
        assertThat(ok(getReq(ROOT+"L2",student)).toString()).contains("L2的要求").doesNotContain("L1的要求");
    }

    @Test
    void aDraftCanBeIncompleteButPublishedContentAndAnswersAreValidated() throws Exception {
        lesson.put("goal","");
        edit("DRAFT",0);
        expect(400,putReq(PAGE,teacher,editBody("PUBLISH",1)));
        lesson.put("goal","补全目标");
        edit("PUBLISH",1);
        JsonNode before=ok(getReq(PAGE,student));
        expect(400,putReq(PAGE+"/study",student,action(before,"ANSWER").put("question",1).put("choice","X").toString()));
        expect(400,putReq(PAGE+"/study",student,action(before,"FOLD").put("question",3).put("folded",true).toString()));
        expect(400,putReq(PAGE+"/study",student,action(before,"SUBMIT").put("text","  ").toString()));
        assertThat(ok(getReq(PAGE,student)).path("progressVersion").asInt()).isZero();
    }
}
