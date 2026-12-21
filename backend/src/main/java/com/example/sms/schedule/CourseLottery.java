package com.example.sms.schedule;

import com.example.sms.audit.RosterHistory.Action;
import com.example.sms.auth.AuthContext;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.Times;
import com.example.sms.workspace.MemberService;
import java.security.SecureRandom;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

/** Mutations share one transaction and the exclusive campus lock with roster changes. */
@Service
class CourseLottery {
    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final EnrollmentService enrollment;
    private final MemberService members;
    private final CampusInbox inbox;
    private final SecureRandom random = new SecureRandom();

    CourseLottery(JdbcTemplate db,EnrollmentGuard guard,EnrollmentService enrollment,
                  MemberService members,CampusInbox inbox) {
        this.db=db;
        this.guard=guard;
        this.enrollment=enrollment;
        this.members=members;
        this.inbox=inbox;
    }

    record Start(String courseId,String expectedCode,Integer expectedRevision,String expectedTeacherId,LocalDate closesOn) {}
    record Entry(Boolean join) {}
    record Draw(boolean closeEarly) {}

    Map<String,Object> start(Start input) {
        var user=AuthContext.require();
        if (!ScheduleStore.admin(user)) throw AuthContext.forbidden();
        String course=input.courseId;
        new OfferingSnapshot(input.expectedRevision,input.expectedCode,input.expectedTeacherId).verify(db,course,true);
        var seats=guard.seats(course,"");
        if (input.closesOn==null || input.closesOn.isBefore(LocalDate.now()) || input.closesOn.isAfter(seats.closes())
                || seats.opens()!=null && input.closesOn.isBefore(seats.opens())) {
            throw conflict("LOTTERY_WINDOW","预选截止日须在选课窗口内，不能早于今天");
        }
        if (seats.used()!=0 || db.queryForObject("""
                SELECT (SELECT COUNT(*) FROM campus_waitlist WHERE course_id=?)
                    + (SELECT COUNT(*) FROM academic_lottery WHERE course_id=?)
                """,Integer.class,course,course)>0) throw conflict("LOTTERY_EXISTS","仅无成员、无候补且未抽签的教学班可开启预选");
        db.update("INSERT INTO academic_lottery(course_id,closes_on,created_by,created_at) VALUES (?,?,?,?)",
                course,input.closesOn,user.userId(),Times.now());
        return Map.of("status","OPEN");
    }

    private LocalDate open(String course) {
        return db.queryForList("SELECT closes_on FROM academic_lottery WHERE course_id=? AND drawn_at IS NULL",
                LocalDate.class,course).stream().findFirst().orElseThrow(()->conflict("DRAW_CLOSED","尚未开放预选或已完成抽签"));
    }

    Map<String,Object> entry(String course,Entry input) {
        var student=AuthContext.requireStudent().userId();
        if (LocalDate.now().isAfter(open(course)) || input.join==null) throw conflict("DRAW_CLOSED","预选已截止或操作无效");
        if (!input.join) {
            db.update("DELETE FROM academic_entry WHERE course_id=? AND student_id=? AND outcome='APPLIED'",course,student);
            return Map.of("status","WITHDRAWN");
        }
        var seats=guard.seats(course,student);
        seats.requireOpen(false);
        var check=enrollment.check(course,student,seats.policy());
        if (check.reason()!=null) throw conflict("ENROLLMENT_BLOCKED",check.reason());
        db.update("""
                INSERT INTO academic_entry(course_id,student_id,applied_at,outcome) VALUES (?,?,?,'APPLIED')
                ON DUPLICATE KEY UPDATE outcome=outcome
                """,course,student,Times.now());
        return Map.of("status","APPLIED");
    }

    Map<String,Object> draw(String course,Draw input) {
        var user=AuthContext.require();
        if (!ScheduleStore.admin(user)) throw AuthContext.forbidden();
        if (!LocalDate.now().isAfter(open(course)) && !input.closeEarly)
            throw conflict("STILL_OPEN","预选仍开放，请确认提前截止后再抽签");
        var seats=guard.seats(course,"");
        if (LocalDate.now().isAfter(seats.ends())) throw conflict("TERM_CLOSED","学期已结束");
        if (seats.opens()!=null && LocalDate.now().isBefore(seats.opens()))
            throw conflict("ADD_NOT_OPEN","预选将于 "+seats.opens()+" 开放，尚不能抽签");
        var ids=new ArrayList<>(db.queryForList("""
                SELECT student_id FROM academic_entry WHERE course_id=? AND outcome='APPLIED' ORDER BY student_id
                """,String.class,course));
        Collections.shuffle(ids,random);
        int rank=0, admitted=0, waiting=0;
        for (String student:ids) {
            var eligibility=enrollment.check(course,student,seats.policy());
            String reason=eligibility.reason();
            String outcome,message;
            if (reason!=null) {
                outcome="INELIGIBLE";
                message="未通过资格复核，"+reason;
            } else if (admitted<seats.limit()-seats.used()) {
                members.admitUnderLock(course,student,eligibility.classId(),Action.DRAWN);
                admitted++;
                outcome="ENROLLED";
                message="已录取";
            } else if (seats.open(LocalDate.now())) {
                enrollment.queueUnderLock(course,student);
                outcome="WAITING";
                message="进入候补第 "+(++waiting)+" 位";
            } else {
                reason="选课期已结束，无法再递补";
                message=reason;
                outcome="INELIGIBLE";
            }
            db.update("UPDATE academic_entry SET outcome=?,draw_rank=?,explanation=? WHERE course_id=? AND student_id=?",
                    outcome,++rank,reason,course,student);
            inbox.notify("STUDENT",student,"预选抽签第 "+rank+" 位，"+message+"。请核对教务申请。","requests","draw-"+course);
        }
        db.update("UPDATE academic_lottery SET drawn_at=?,drawn_by=? WHERE course_id=?",Times.now(),user.userId(),course);
        return Map.of("applicants",ids.size(),"admitted",admitted,"waiting",waiting);
    }
}
