package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@TestPropertySource(properties =
        "spring.datasource.url=jdbc:h2:mem:roster_history;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE")
@DirtiesContext
@Transactional(propagation = Propagation.NOT_SUPPORTED)
class RosterHistoryTest extends ApiTestSupport {
    private static final String ENROLL = "/api/schedule/enroll/";
    private static final String QUEUE = "/api/schedule/waitlist/";
    private static final String HISTORY = "/api/campus/history?kind=roster&q=";
    private String student, other, teacher, office;

    @BeforeEach
    void loginRoles() throws Exception {
        student = studentToken();
        other = login("s2026010102");
        teacher = teacherToken();
        office = login("admin01");
    }

    private void create(String id, int seats) {
        jdbc.update("INSERT INTO campus_term VALUES (?,?,'2020-01-01','2099-12-31')", id, id);
        for (String code : List.of(id, id+"b")) {
            jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES (?,?,?, ?,CURRENT_TIMESTAMP)",
                    code, code, "实验课", code.equals(id) ? "t_01" : "t_02");
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?,?,?,2,?)",
                    code, id, id, seats);
        }
    }

    private String join(String id, String token) throws Exception {
        return ok(postReq(ENROLL+id, token, "{}")).get("status").asText();
    }

    private String version(String id, String token) throws Exception {
        var catalog = ok(getReq("/api/schedule/enroll?termId=" + id, token));
        for (var c : catalog.path("courses"))
            if (c.path("courseId").asText().equals(id)) return c.path("rosterVersion").asText("0");
        throw new AssertionError("missing course " + id);
    }

    private String seen(String version) {
        return "?expectedRosterVersion=" + version;
    }

    private int members(String id) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id=?", Integer.class, id);
    }

    private String switchTo(String id) throws Exception {
        return ENROLL+id+"b?replaceCourseId="+id+"&expectedSourceTeacherId=t_01&expectedTargetTeacherId=t_02"
                +"&expectedSourceRosterVersion="+ok(getReq("/api/schedule/enroll?termId="+id,student))
                .path("switchSources").path(id+"b").path("rosterVersion").asText("0");
    }

    @Test
    void staleWithdrawalAndTeacherRemovalDoNotDeleteAReplacementSeatInTheSameGroup() throws Exception {
        String id="RH1";
        create(id,10);
        join(id,other);
        join(id,student);
        String old=version(id,student);
        String path="/api/teacher/courses/"+id+"/members";
        var rows=ok(getReq(path,teacher)).path("members");
        var member=rows.get(0);
        assertThat(member.path("studentId").asText()).isEqualTo("stu_0101");
        String previous=member.path("rosterVersion").asText("0");
        ok(deleteReq(ENROLL+id+seen(old),student));
        join(id,student);
        assertThat(expect(409,deleteReq(ENROLL+id+seen(old),student)).get("error").asText()).isEqualTo("ROSTER_CHANGED");
        expect(409,deleteReq(path+"/stu_0101"+seen(previous),teacher));
        expect(409,deleteReq(ENROLL+id,student));
        expect(409,deleteReq(path+"/stu_0101",teacher));
        assertThat(members(id)).isEqualTo(2);
        String current=version(id,student);
        assertThat(current).isNotEqualTo(old);
        assertThat(current).isEqualTo(ok(getReq(path,teacher)).at("/members/0/rosterVersion").asText());
        ok(deleteReq(path+"/stu_0101"+seen(current),teacher));
        assertThat(members(id)).isOne();
    }

    @Test
    void cancellingAnOldTicketPreservesNewPositionAndPromotion() throws Exception {
        String id="RH2";
        create(id,1);
        join(id,student);
        assertThat(join(id,other)).isEqualTo("WAITING");
        String old=version(id,other);
        ok(deleteReq(QUEUE+id+seen(old),other));
        join(id,other);
        expect(409,deleteReq(QUEUE+id+seen(old),other));
        expect(409,deleteReq(QUEUE+id,other));
        assertThat(version(id,other)).isNotEqualTo(old);
        ok(deleteReq(ENROLL+id+seen(version(id,student)),student));
        assertThat(members(id)).isOne();
        assertThat(jdbc.queryForObject("SELECT student_id FROM course_member WHERE course_id=?",String.class,id))
                .isEqualTo("stu_0102");
        expect(409,deleteReq(QUEUE+id+seen(old),other));
        assertThat(members(id)).isOne();
    }

    @Test
    void staleSwitchOrJoinCannotUndoAnIntentionalChange() throws Exception {
        String id="RH3";
        create(id,2);
        String unselected=version(id,student);
        join(id,student);
        String oldSwitch=switchTo(id);
        ok(deleteReq(ENROLL+id+seen(version(id,student)),student));
        expect(409,postReq(ENROLL+id+seen(unselected),student,"{}"));
        assertThat(members(id)).isZero();
        join(id,student);
        expect(409,postReq(oldSwitch,student,"{}"));
        assertThat(members(id)).isOne();
        assertThat(members(id+"b")).isZero();
        assertThat(ok(postReq(switchTo(id),student,"{}")).path("status").asText()).isEqualTo("SWITCHED");
        assertThat(members(id)).isZero();
        assertThat(members(id+"b")).isOne();
    }

    @Test
    void adminCanFindRelatedEventsWithoutExposingThemToOtherRoles() throws Exception {
        String id="RH4";
        create(id,1);
        join(id,student);
        join(id,student);
        join(id,other);
        join(id,other);
        ok(deleteReq(ENROLL+id+seen(version(id,student)),student));
        expect(403,getReq(HISTORY+id,teacher));
        expect(403,getReq(HISTORY+id,student));
        JsonNode rows=ok(getReq(HISTORY+id,office)).path("rows");
        assertThat(rows).hasSize(4);
        assertThat(rows.get(0).get("event_type").asText()).isEqualTo("PROMOTED");
        assertThat(rows.get(0).get("student_id").asText()).isEqualTo("stu_0102");
        assertThat(rows.get(1).get("event_type").asText()).isEqualTo("LEFT");
        assertThat(rows.get(1).get("actor_id").asText()).isEqualTo("stu_0101");
        String request=rows.get(0).get("request_id").asText();
        assertThat(request).matches("[a-f0-9]{32}").isEqualTo(rows.get(1).get("request_id").asText());
        assertThat(ok(getReq(HISTORY+request,office)).path("rows")).hasSize(2);
        assertThat(rows.toString()).doesNotContain("password", "token", "login_name");
    }

    @Test
    void failedSwitchRollsBackAuditAndDoesNotInvalidateOriginalVersion() throws Exception {
        String id="RH5";
        create(id,1);
        join(id,student);
        join(id+"b",other);
        String old=version(id,student);
        expect(409,postReq(switchTo(id),student,"{}"));
        assertThat(version(id,student)).isEqualTo(old);
        assertThat(ok(getReq(HISTORY+id,office)).path("rows")).hasSize(2);
        assertThat(members(id)).isOne();
        assertThat(members(id+"b")).isOne();
    }

    @Test
    void bulkReviewIsInvalidatedEvenIfASeatIsRemovedAndRestored() throws Exception {
        String id="RH6";
        create(id,10);
        String path="/api/teacher/courses/"+id+"/members:bulk";
        var empty=ok(postReq(path,teacher,"{\"classId\":\"cls_01\",\"dryRun\":true}"));
        join(id,student);
        ok(deleteReq(ENROLL+id+seen(version(id,student)),student));
        expect(409,postReq(path,teacher,"{\"classId\":\"cls_01\",\"preview\":"+empty.get("preview")+"}"));
        assertThat(members(id)).isZero();
        join(id,student);
        var body=ok(postReq(path,teacher,"{\"classId\":\"cls_01\",\"dryRun\":true}"));
        String confirm="{\"classId\":\"cls_01\",\"preview\":"+body.get("preview")+"}";
        ok(deleteReq(ENROLL+id+seen(version(id,student)),student));
        join(id,student);
        expect(409,postReq(path,teacher,confirm));
        assertThat(members(id)).isOne();
        var fresh=ok(postReq(path,teacher,"{\"classId\":\"cls_01\",\"dryRun\":true}"));
        String updated="{\"classId\":\"cls_01\",\"preview\":"+fresh.get("preview")+"}";
        assertThat(ok(postReq(path,teacher,updated)).get("added").asInt()).isEqualTo(5);
        assertThat(ok(postReq(path,teacher,updated)).get("added").asInt()).isZero();
        var rows=ok(getReq(HISTORY+id,office)).path("rows");
        assertThat(rows).hasSize(10);
        assertThat(rows.get(0).get("actor_role").asText()).isEqualTo("TEACHER");
        assertThat(rows.get(0).get("request_id").asText()).isEqualTo(rows.get(4).get("request_id").asText());
    }
}
