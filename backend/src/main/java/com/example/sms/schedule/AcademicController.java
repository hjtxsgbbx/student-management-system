package com.example.sms.schedule;

import com.example.sms.auth.AuthContext;
import com.example.sms.campus.PageWindow;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.fasterxml.jackson.core.JsonProcessingException;
import java.time.LocalDate;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.ColumnMapRowMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/academic")
public class AcademicController {
    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final ScheduleStore store;
    private final AcademicRules rules;
    private final AcademicRequests requests;
    private final ApprovalArchive archive;
    private final CourseLottery lottery;

    AcademicController(JdbcTemplate db, EnrollmentGuard guard, ScheduleStore store, AcademicRules rules,
                       AcademicRequests requests, ApprovalArchive archive, CourseLottery lottery) {
        this.db=db;
        this.guard=guard;
        this.store=store;
        this.rules=rules;
        this.requests=requests;
        this.archive=archive;
        this.lottery=lottery;
    }

    @GetMapping
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public Map<String,Object> desk(@RequestParam(defaultValue="1") int page,
                                   @RequestParam(required=false) String requestId,
                                   @RequestParam(required=false) String approvedQuery) {
        var u=AuthContext.require();
        boolean admin=ScheduleStore.admin(u);
        if (approvedQuery!=null) {
            if (!admin) throw AuthContext.forbidden();
            if (requestId!=null) throw ValidationEx.field("approvedQuery",null,"查询全部补课时不能指定单条申请");
            return archive.searchApproved(u,approvedQuery,page);
        }
        var result=new LinkedHashMap<String,Object>();
        var now=Times.now();
        result.put("now",Times.of(now));
        result.put("today",now.toLocalDate());
        result.put("localTime",now.toLocalTime());
        result.put("terms",db.queryForList("SELECT term_id,title,ends_on FROM campus_term ORDER BY starts_on DESC,term_id"));
        if (admin) {
            result.put("policies",db.queryForList("SELECT * FROM academic_policy ORDER BY term_id,cohort"));
            result.put("classes",db.queryForList("SELECT class_id,name FROM school_class ORDER BY name"));
        } else {
            result.put("board",store.board());
            if (u.isStudent()) result.put("credits",rules.credits(u.userId(),""));
        }
        String filter=admin?"1=1":u.isTeacher()
                ? "(actor_role='TEACHER' AND actor_id=? OR kind='DEFER' AND teacher_id=?)"
                : "actor_role='STUDENT' AND actor_id=?";
        Object[] args=admin?new Object[0]:u.isTeacher()?new Object[]{u.userId(),u.userId()}:new Object[]{u.userId()};
        int count;
        if (requestId==null) {
            count=db.queryForObject("SELECT COUNT(*) FROM academic_request WHERE "+filter,Integer.class,args);
        } else {
            filter+=" AND request_id=?";
            args=Arrays.copyOf(args,args.length+1);
            args[args.length-1]=requestId;
            // MySQL may compare identifiers without regard to case. Match the receipt exactly.
            count=db.queryForList("SELECT request_id FROM academic_request WHERE "+filter,String.class,args)
                    .contains(requestId)?1:0;
        }
        var window=PageWindow.of(page,25,count);
        result.put("page",window);
        var applications=count==0?List.<Map<String,Object>>of():db.queryForList("""
                SELECT request_id,kind,actor_id,actor_role,actor_name,r.term_id,r.course_id,summary,reason,evidence,status,
                       version,teacher_note,teacher_id,decision,reviewed_by,submitted_at,teacher_at,decided_at,
                       proposed_slot,open_key,session_version,r.session_id AS source_session,c.name AS course_name,c.code AS section_code,o.subject_code,
                       r.submitted_name,r.submitted_code,
                       (SELECT s.sno FROM student s WHERE r.actor_role='STUDENT' AND r.open_key IS NOT NULL
                            AND s.student_id=r.actor_id) AS actor_sno
                FROM academic_request r
                LEFT JOIN campus_offering o ON o.course_id=r.course_id AND o.term_id=r.term_id
                    AND r.kind='EXTRA' AND r.status='APPROVED'
                LEFT JOIN course c ON c.course_id=o.course_id
                WHERE
                """+filter+" ORDER BY CASE WHEN open_key IS NULL THEN 1 ELSE 0 END,submitted_at DESC,request_id DESC LIMIT 25 OFFSET "
                +window.offset(),args);
        archive.addWeeklyDetails(applications,u);
        result.put("requests",applications);
        var mapper=new ColumnMapRowMapper();
        result.put("lotteries",db.query("""
                SELECT l.course_id,l.closes_on,l.drawn_at,c.name,o.subject_code,c.code AS section_code,t.title,
                       o.add_opens_on,t.ends_on,
                       o.capacity,(SELECT COUNT(*) FROM academic_entry e WHERE e.course_id=c.course_id) AS applicants,
                       a.outcome,a.draw_rank,a.explanation
                FROM academic_lottery l JOIN course c ON c.course_id=l.course_id
                JOIN campus_offering o ON o.course_id=c.course_id JOIN campus_term t ON t.term_id=o.term_id
                LEFT JOIN academic_entry a ON a.course_id=l.course_id AND a.student_id=?
                WHERE (?='' OR c.owner_teacher_id=?) ORDER BY l.created_at DESC,l.course_id
                """,(rs,i)->{
            var row=mapper.mapRow(rs,i);
            var today=now.toLocalDate();
            var opens=rs.getObject("add_opens_on",LocalDate.class);
            boolean pending=rs.getTimestamp("drawn_at")==null;
            boolean expired=pending && today.isAfter(rs.getObject("ends_on",LocalDate.class));
            row.put("expired",expired);
            row.put("can_enter",pending && !expired && (opens==null || !today.isBefore(opens))
                    && !today.isAfter(rs.getObject("closes_on",LocalDate.class)));
            return row;
        },u.isStudent()?u.userId():"",u.isTeacher()?u.userId():"",u.userId()));
        if (admin) result.put("draws",db.queryForList("""
                SELECT a.course_id,s.name,s.sno,a.student_id,a.draw_rank,a.outcome,a.explanation FROM academic_entry a
                JOIN student s ON s.student_id=a.student_id WHERE a.draw_rank IS NOT NULL ORDER BY a.course_id,a.draw_rank
                """));
        return result;
    }

    @PutMapping("/policies")
    @Transactional(isolation=Isolation.READ_COMMITTED,rollbackFor=Exception.class)
    public Map<String,Integer> policy(@RequestBody AcademicRules.Policy input) {
        guard.lock();
        return Map.of("version",rules.save(input));
    }

    @PostMapping("/requests")
    public Map<String,String> apply(@RequestBody AcademicRequests.Application input) throws JsonProcessingException {
        return requests.apply(input);
    }

    @PostMapping("/requests/{id}/decision")
    public Map<String,String> decide(@PathVariable String id,@RequestBody AcademicRequests.Decision input) throws JsonProcessingException {
        return requests.decide(id,input);
    }

    @PostMapping("/lotteries")
    @Transactional(isolation=Isolation.READ_COMMITTED,rollbackFor=Exception.class)
    public Map<String,Object> start(@RequestBody CourseLottery.Start input) {
        guard.lock();
        return lottery.start(input);
    }

    @PutMapping("/lotteries/{course}/entry")
    @Transactional(isolation=Isolation.READ_COMMITTED,rollbackFor=Exception.class)
    public Map<String,Object> enter(@PathVariable String course,@RequestBody CourseLottery.Entry input) {
        guard.lock();
        return lottery.entry(course,input);
    }

    @PostMapping("/lotteries/{course}/draw")
    @Transactional(isolation=Isolation.READ_COMMITTED,rollbackFor=Exception.class)
    public Map<String,Object> draw(@PathVariable String course,@RequestBody CourseLottery.Draw input) {
        guard.lock();
        return lottery.draw(course,input);
    }
}
