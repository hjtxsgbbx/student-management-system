package com.example.sms.schedule;

import com.example.sms.ApiTestSupport;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import static org.assertj.core.api.Assertions.assertThat;

class StudentRemindersTest extends ApiTestSupport {
    @Autowired StudentReminders reminders;

    private int count(String student,String prefix) {
        return jdbc.queryForObject("""
                SELECT COUNT(*) FROM campus_notice WHERE recipient=? AND event_key LIKE ?
                AND (event_key='due-exam-exam-1' OR event_key IN (
                    SELECT CONCAT('due-add-',course_id) FROM campus_offering WHERE term_id='soon'))
                """, Integer.class, student,"due-"+prefix+"-%");
    }

    @Test void examsOnlyReachMembersAndMovesCancelTheOldMessageWithoutTouchingOtherMail() throws Exception {
        String admin=login("admin01"), student=studentToken();
        LocalDate tomorrow=LocalDate.now().plusDays(1);
        String course=create(admin,tomorrow);
        ok(postReq("/api/schedule/enroll/"+course,student,"{}"));
        jdbc.update("INSERT INTO campus_room VALUES ('exam-room','明德考场',48)");
        jdbc.update("""
                INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                VALUES ('exam-1',?,'exam-room','EXAM',?,'15:30','16:30')
                """,course,tomorrow);
        reminders.run();
        reminders.run();
        assertThat(count("stu_0101","exam")).isOne();
        assertThat(count("stu_0102","exam")).isZero();
        assertThat(count("stu_0101","add")).isZero();
        jdbc.update("UPDATE campus_notice SET seen_at=CURRENT_TIMESTAMP WHERE event_key='due-exam-exam-1'");
        ok(putReq("/api/schedule/sessions/exam-1",admin,"""
                {"version":1,"slot":{"courseId":"%s","roomId":"exam-room","date":"%s","start":"15:30","end":"16:30"}}
                """.formatted(course,tomorrow)));
        reminders.run();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key='due-exam-exam-1' AND seen_at IS NOT NULL",Integer.class)).isOne();
        ok(putReq("/api/schedule/sessions/exam-1",admin,"""
                {"version":1,"slot":{"courseId":"%s","roomId":"exam-room","date":"%s","start":"16:00","end":"17:00"}}
                """.formatted(course,tomorrow.plusDays(5))));
        reminders.run();
        assertThat(count("stu_0101","exam")).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key LIKE 'move-exam-1-%'",Integer.class)).isOne();
    }

    @Test void deadlineTargetsEligibleApplicantsAndCurriculumAndRespectsReadState() throws Exception {
        String admin=login("admin01"), student=studentToken(), other=login("s2026010102");
        LocalDate tomorrow=LocalDate.now().plusDays(1);
        String course=create(admin,tomorrow);
        ok(postReq("/api/schedule/enroll/"+course,student,"{}"));
        ok(postReq("/api/schedule/enroll/"+course,other,"{}"));
        reminders.run();
        assertThat(count("stu_0101","add")).isZero();
        assertThat(count("stu_0102","add")).isOne();
        assertThat(count("stu_0103","add")).isZero();
        jdbc.update("UPDATE campus_notice SET seen_at=CURRENT_TIMESTAMP WHERE event_key=?","due-add-"+course);
        reminders.run();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key=? AND seen_at IS NULL",Integer.class,"due-add-"+course)).isZero();
        ok(deleteReq("/api/schedule/waitlist/"+currentRoster(course,other),other));
        assertThat(count("stu_0102","add")).isZero();
        ok(postReq("/api/results/curriculum",admin,"{\"classId\":\"cls_01\",\"courseId\":\""+course+"\"}"));
        reminders.run();
        assertThat(count("stu_0102","add")).isOne();
        assertThat(count("stu_0101","add")).isZero();
        String id=jdbc.queryForObject("SELECT notice_id FROM campus_notice WHERE recipient='stu_0102' AND event_key=?",String.class,"due-add-"+course);
        ok(postReq("/api/campus/notices/"+id+"/read",other,"{}"));
        ok(postReq("/api/schedule/enroll/"+course,other,"{}"));
        ok(deleteReq("/api/schedule/waitlist/"+currentRoster(course,other),other));
        reminders.run();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE notice_id=? AND seen_at IS NOT NULL",Integer.class,id)).isOne();
        jdbc.update("UPDATE student SET class_id='cls_02' WHERE student_id='stu_0102'");
        reminders.run();
        assertThat(count("stu_0102","add")).isZero();
        jdbc.update("UPDATE student SET class_id='cls_01' WHERE student_id='stu_0102'");
        reminders.run();
        assertThat(count("stu_0102","add")).isOne();
        ok(putReq("/api/campus/offerings/"+course,admin,"""
                {"expectedTeacherId":"t_01","code":"RE-11","name":"阅读","revision":0,"addClosesOn":"%s"}
                """.formatted(tomorrow.plusDays(3))));
        reminders.run();
        assertThat(count("stu_0102","add")).isZero();
    }

    @Test void cancellingOneApplicationPreservesTheOtherReadReminderUntilAdmission() throws Exception {
        String admin=login("admin01"), student=studentToken(), other=login("s2026010102");
        LocalDate tomorrow=LocalDate.now().plusDays(1);
        String a=create(admin,tomorrow);
        String b=ok(postReq("/api/campus/offerings",admin,"""
                {"teacherId":"t_02","code":"RE-11","name":"阅读","termId":"soon","capacity":1,"credits":3,"addClosesOn":"%s"}
                """.formatted(tomorrow))).get("courseId").asText();
        ok(postReq("/api/schedule/enroll/"+a,student,"{}"));
        ok(postReq("/api/schedule/enroll/"+b,login("s2026010103"),"{}"));
        for (String course:new String[]{a,b}) ok(postReq("/api/schedule/enroll/"+course,other,"{}"));
        reminders.run();
        assertThat(count("stu_0102","add")).isEqualTo(2);
        jdbc.update("UPDATE campus_notice SET seen_at=CURRENT_TIMESTAMP WHERE event_key=?","due-add-"+b);
        ok(deleteReq("/api/schedule/waitlist/"+a,other));
        reminders.run();
        assertThat(count("stu_0102","add")).isOne();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE event_key=? AND seen_at IS NOT NULL",
                Integer.class,"due-add-"+b)).isOne();
        ok(deleteReq("/api/schedule/enroll/"+a,student));
        ok(postReq("/api/schedule/enroll/"+a,other,"{}"));
        reminders.run();
        assertThat(count("stu_0102","add")).isZero();
    }

    private String create(String admin,LocalDate deadline) throws Exception {
        jdbc.update("INSERT INTO campus_term VALUES ('soon','提醒学期','2001-01-01','2199-01-01')");
        return ok(postReq("/api/campus/offerings",admin,"""
                {"teacherId":"t_01","code":"RE-11","name":"阅读","termId":"soon","capacity":1,"credits":3,"addClosesOn":"%s"}
                """.formatted(deadline))).get("courseId").asText();
    }
}
