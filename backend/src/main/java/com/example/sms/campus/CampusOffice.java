package com.example.sms.campus;

import com.example.sms.auth.CurrentUser;
import com.example.sms.auth.Passwords;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.course.CourseService;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.directory.DirectoryOperationsService;
import com.example.sms.directory.dto.TransferStudentRequest;
import com.example.sms.schedule.EnrollmentGuard;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(isolation=Isolation.READ_COMMITTED)
public class CampusOffice {
    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final CourseService courses;
    private final CampusInbox inbox;
    private final DirectoryOperationsService directory;
    private final Passwords passwords;

    public CampusOffice(JdbcTemplate db, EnrollmentGuard guard, CourseService courses,
                        CampusInbox inbox, DirectoryOperationsService directory, Passwords passwords) {
        this.db=db;
        this.guard=guard;
        this.courses=courses;
        this.inbox=inbox;
        this.directory=directory;
        this.passwords=passwords;
    }

    private static String id() { return UUID.randomUUID().toString().replace("-", ""); }

    private static ApiException conflict(String code, String detail) {
        return ApiException.of(HttpStatus.CONFLICT,code,detail);
    }

    private int count(String sql, Object... args) {
        return db.queryForObject(sql, Integer.class, args);
    }

    private void record(CurrentUser actor, String action, String details) {
        db.update("INSERT INTO campus_log(event_id,actor,action_name,details,created_at) VALUES (?,?,?,?,?)",
                id(),actor.name()+" · "+actor.userId(),action,details,Times.now());
    }

    private String teacher(String id, boolean allowDisabled) {
        String name = db.queryForList("SELECT name FROM teacher WHERE teacher_id=? FOR UPDATE", String.class,id)
                .stream().findFirst().orElseThrow(() -> conflict("NO_TEACHER","教师不存在，请刷新"));
        if (!allowDisabled && count("SELECT COUNT(*) FROM campus_hold WHERE teacher_id=?",id)>0)
            throw conflict("DISABLED","请先启用该教师账号");
        return name;
    }

    public Map<String,Object> staff(CurrentUser actor, CampusController.Staff input) {
        guard.lock();
        String login=input.login();
        if (count("""
                SELECT (SELECT COUNT(*) FROM teacher WHERE login_name=?) +
                       (SELECT COUNT(*) FROM student WHERE login_name=?) +
                       (SELECT COUNT(*) FROM campus_admin WHERE login_name=?)
                """,login,login,login)>0) throw conflict("LOGIN_TAKEN","登录名已使用，请更换");
        String teacherId=id();
        String initial=passwords.initialPassword();
        db.update("""
                INSERT INTO teacher(teacher_id,login_name,name,department,password,created_at) VALUES(?,?,?,?,?,?)
                """,teacherId,login,input.name().strip(),input.department().strip(),passwords.encode(initial),Times.now());
        record(actor,"新建教师",input.name()+" · "+login);
        return Map.of("teacherId",teacherId,"loginName",login,"initialPassword",initial);
    }

    public void state(CurrentUser actor, String teacherId, boolean enabled) {
        guard.lock();
        String name=teacher(teacherId,true);
        boolean held=count("SELECT COUNT(*) FROM campus_hold WHERE teacher_id=?",teacherId)>0;
        if (enabled == !held) return;
        if (enabled) {
            db.update("DELETE FROM campus_hold WHERE teacher_id=?",teacherId);
        } else {
            int n=count("SELECT COUNT(*) FROM course WHERE owner_teacher_id=?",teacherId);
            if (n>0) throw conflict("HANDOFF_FIRST","还有 "+n+" 门课程，请先交接授课任务");
            db.update("INSERT INTO campus_hold(teacher_id,disabled_at) VALUES(?,?)",teacherId,Times.now());
            db.update("DELETE FROM auth_session WHERE role='TEACHER' AND user_id=?",teacherId);
        }
        record(actor,enabled?"启用教师":"停用教师",name+" · "+teacherId);
    }

    public String term(CurrentUser actor, CampusController.Term input) {
        guard.lock();
        if (input.end().isBefore(input.start()) || input.start().getYear()<1900 || input.end().getYear()>2200)
            throw ApiException.of(HttpStatus.BAD_REQUEST,"DATES","请检查学期起止日期");
        if (count("SELECT COUNT(*) FROM campus_term WHERE title=?", input.title().strip())>0)
            throw conflict("TERM_EXISTS","这个学期名称已使用");
        String key=id();
        db.update("INSERT INTO campus_term(term_id,title,starts_on,ends_on) VALUES (?,?,?,?)",
                key,input.title().strip(),input.start(),input.end());
        record(actor,"创建学期",input.title()+" · "+input.start()+" — "+input.end());
        return key;
    }

    public String offer(CurrentUser actor, CampusController.Offering input) {
        guard.lock();
        String title=db.queryForList("SELECT title FROM campus_term WHERE term_id=?",String.class,input.termId())
                .stream().findFirst().orElseThrow(()->conflict("NO_TERM","请选择有效学期"));
        String owner=teacher(input.teacherId(),false);
        if (count("SELECT COUNT(*) FROM campus_offering WHERE term_id=? AND subject_code=?",
                input.termId(),input.code())>0) throw conflict("DUPLICATE_OFFERING","该课程已在这个学期开设，请切换学期");
        String courseId=input.existingId();
        if (courseId!=null && !courseId.isBlank()) {
            var c=courses.requireOwnedCourseForWrite(input.teacherId(),courseId);
            if (!c.getCode().equals(input.code()) || !c.getName().equals(input.name())
                    || count("SELECT COUNT(*) FROM campus_offering WHERE course_id=?",courseId)>0)
                throw conflict("CHANGED","课程信息已变，请刷新后再归档");
            if (count("SELECT COUNT(*) FROM course_member WHERE course_id=?",courseId)>input.capacity())
                throw conflict("CAPACITY","容量不能低于已选人数");
        } else {
            // Legacy clients require a unique 20-character offering code. The catalog code is stable across terms.
            String code=input.code();
            if (count("SELECT COUNT(*) FROM course WHERE code=?",code)>0)
                code=code.substring(0,Math.min(11,code.length()))+"-"+id().substring(0,8).toUpperCase(java.util.Locale.ROOT);
            courseId=courses.create(input.teacherId(),new CreateCourseRequest(code,input.name().strip(),input.coverKey())).courseId();
        }
        db.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES(?,?,?,?,?)",
                courseId,input.termId(),input.code(),input.credits(),input.capacity());
        String message=title+" · "+input.code()+" · "+input.name();
        record(actor,"安排开课",message+" · "+owner);
        inbox.notify("TEACHER",input.teacherId(),"已分配课程 · "+message,"home","assignment-"+courseId);
        return courseId;
    }

    public void handoff(CurrentUser actor,String courseId,CampusController.Handoff input) {
        guard.lock();
        if (input.from().equals(input.to())) throw conflict("SAME_OWNER","请选择另一位接任教师");
        String before=teacher(input.from(),true);
        String after=teacher(input.to(),false);
        var course=courses.requireOwnedCourseForWrite(input.from(),courseId);
        guard.checkHandoff(courseId,input.to());
        if (db.update("UPDATE course SET owner_teacher_id=? WHERE course_id=? AND owner_teacher_id=?",
                input.to(),courseId,input.from())!=1) throw conflict("STALE","课程归属已变化，请刷新");
        record(actor,"授课交接",course.getCode()+" · "+before+" → "+after);
        String key="handoff-"+id();
        inbox.notify("TEACHER",input.to(),"已接任《"+course.getName()+"》，请核对课表和班级。","home",key);
        inbox.notify("TEACHER",input.from(),"《"+course.getName()+"》已交接。","home",key);
    }

    public void program(CurrentUser actor, String classId, CampusController.Program input) {
        guard.lock();
        String name=db.queryForList("SELECT name FROM school_class WHERE class_id=? FOR UPDATE",String.class,classId)
                .stream().findFirst().orElseThrow(()->conflict("NO_CLASS","班级不存在"));
        db.update("""
                INSERT INTO campus_program(class_id,faculty,major,entry_year) VALUES(?,?,?,?)
                ON DUPLICATE KEY UPDATE faculty=?,major=?,entry_year=?
                """,classId,input.faculty().strip(),input.major().strip(),input.year(),
                input.faculty().strip(),input.major().strip(),input.year());
        record(actor,"班级归属",name+" · "+input.faculty()+" · "+input.major()+" · "+input.year()+" 级");
    }

    public Map<String,Object> transfer(CurrentUser actor,String studentId,CampusController.Transfer input) {
        guard.lock();
        var result=directory.transferStudent(studentId,
                new TransferStudentRequest(input.classId(),input.expectedClassId(),input.reason()));
        record(actor,"学籍转班",result.get("sno")+" · 转入 "+result.get("className"));
        return result;
    }
}
