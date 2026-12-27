package com.example.sms.campus;

import com.example.sms.course.TeachingPolicy;

import com.example.sms.auth.CurrentUser;
import com.example.sms.auth.Passwords;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.course.CourseService;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.directory.DirectoryOperationsService;
import com.example.sms.directory.dto.TransferStudentRequest;
import com.example.sms.schedule.EnrollmentGuard;
import java.math.BigDecimal;
import java.time.LocalDate;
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
    @org.springframework.beans.factory.annotation.Value("${sms.allow-parallel-sections:false}")
    private boolean parallelSections;

    boolean allowsParallelSections() { return parallelSections && !teachingPolicy.coreTeaching(); }

    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final CourseService courses;
    private final CampusInbox inbox;
    private final DirectoryOperationsService directory;
    private final Passwords passwords;
    private final TeachingPolicy teachingPolicy;

    public CampusOffice(JdbcTemplate db, EnrollmentGuard guard, CourseService courses,
                        CampusInbox inbox, DirectoryOperationsService directory, Passwords passwords,
                        TeachingPolicy teachingPolicy) {
        this.db=db;
        this.guard=guard;
        this.courses=courses;
        this.inbox=inbox;
        this.directory=directory;
        this.passwords=passwords;
        this.teachingPolicy=teachingPolicy;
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
            db.update("DELETE FROM account_recovery WHERE role='TEACHER' AND user_id=?",teacherId);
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

    private record TermInfo(String title, LocalDate end) {}

    private TermInfo termInfo(String termId) {
        return db.query("SELECT title,ends_on FROM campus_term WHERE term_id=?",
                (rs,i) -> new TermInfo(rs.getString(1),rs.getObject(2,LocalDate.class)),termId)
                .stream().findFirst().orElseThrow(()->conflict("NO_TERM","请选择有效学期"));
    }

    // Null means immediate opening or the last day of term. Either deadline may come first.
    private static void checkWindow(LocalDate end, LocalDate open, LocalDate add, LocalDate drop) {
        if (add == null) add=end;
        if (drop == null) drop=end;
        if (add.isAfter(end) || drop.isAfter(end) || add.getYear()<1900 || drop.getYear()<1900
                || (open!=null && (open.getYear()<1900 || open.isAfter(add) || open.isAfter(drop))))
            throw ApiException.of(HttpStatus.BAD_REQUEST,"WINDOW_DATES",
                    "选课和退课截止日均须介于开放日和学期末之间，日期不能早于 1900 年");
    }

    // All creation, archival, edits and handoffs hold the exclusive campus lock.
    private void checkSection(String termId, String code, String owner, String name, BigDecimal credits) {
        if (!allowsParallelSections() && count("""
                SELECT COUNT(*) FROM campus_offering o JOIN course c ON c.course_id=o.course_id
                WHERE o.term_id=? AND o.subject_code=? AND c.owner_teacher_id=?
                """,termId,code,owner)>0)
            throw conflict("DUPLICATE_OFFERING","同一学期同一科目不能重复分配给同一教师");
        if (count("""
                SELECT COUNT(*) FROM campus_offering o JOIN course c ON c.course_id=o.course_id
                WHERE o.term_id=? AND o.subject_code=? AND (o.credits<>? OR c.name<>?)
                """,termId,code,credits,name)>0)
            throw conflict("SECTION_MISMATCH","同一学期同一科目的平行班须使用相同名称和学分");
    }

    private void checkCapacity(String courseId, int capacity) {
        int members=count("SELECT COUNT(*) FROM course_member WHERE course_id=?",courseId);
        if (capacity<members)
            throw conflict("CAPACITY","已有 "+members+" 人在册，选课容量不能低于 "+members+" 人");
    }

    @Transactional(noRollbackFor=ApiException.class)
    void validateNewOffering(CampusController.Offering input) {
        // Preview does not reserve seats or acquire the teacher lock. Submission rechecks under the campus lock.
        if (count("SELECT COUNT(*) FROM teacher WHERE teacher_id=?",input.teacherId())==0)
            throw conflict("NO_TEACHER","教师不存在，请刷新");
        if (count("SELECT COUNT(*) FROM campus_hold WHERE teacher_id=?",input.teacherId())>0)
            throw conflict("DISABLED","请先启用该教师账号");
        checkOffering(input);
    }

    private TermInfo checkOffering(CampusController.Offering input) {
        TermInfo term=termInfo(input.termId());
        checkWindow(term.end(),input.addOpensOn(),input.addClosesOn(),input.dropClosesOn());
        // Preview and commit use the same rule. Archiving links the existing row
        // and verifies the original identity in offer(), without creating a code.
        if (teachingPolicy.coreTeaching() && (input.existingId()==null || input.existingId().isBlank())
                && courses.codeInUse(input.code()))
            throw conflict("COURSE_CODE_IN_USE","该课程代码已被使用，请选择原课程归档或更换代码");
        checkSection(input.termId(),input.code(),input.teacherId(),input.name().strip(),input.credits());
        return term;
    }

    public String offer(CurrentUser actor, CampusController.Offering input) {
        guard.lock();
        String owner=teacher(input.teacherId(),false);
        TermInfo term=checkOffering(input);
        String courseId=input.existingId();
        if (courseId!=null && !courseId.isBlank()) {
            var c=courses.requireOwnedCourseForWrite(input.teacherId(),courseId);
            if (!c.getCode().equals(input.code()) || !c.getName().equals(input.name())
                    || count("SELECT COUNT(*) FROM campus_offering WHERE course_id=?",courseId)>0)
                throw conflict("CHANGED","课程信息已变，请刷新后再归档");
            checkCapacity(courseId,input.capacity());
            if (count("""
                    SELECT COUNT(*) FROM course_member m JOIN course_member other ON m.student_id=other.student_id
                    JOIN campus_offering o ON o.course_id=other.course_id
                    WHERE m.course_id=? AND o.term_id=? AND o.subject_code=?
                    """,courseId,input.termId(),input.code())>0)
                throw conflict("ENROLLMENT_CONFLICT","有成员已选同学期的其他平行班，不能归档");
        } else {
            // Legacy clients require a unique 20-character offering code. The catalog code is stable across terms.
            String code=input.code();
            if (!teachingPolicy.coreTeaching() && courses.codeInUse(code))
                code=code.substring(0,Math.min(11,code.length()))+"-"+id().substring(0,8).toUpperCase(java.util.Locale.ROOT);
            courseId=courses.create(input.teacherId(),new CreateCourseRequest(code,input.name(),input.coverKey())).courseId();
        }
        db.update("""
                INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity,
                    add_opens_on,add_closes_on,drop_closes_on) VALUES(?,?,?,?,?,?,?,?)
                """,courseId,input.termId(),input.code(),input.credits(),input.capacity(),
                input.addOpensOn(),input.addClosesOn(),input.dropClosesOn());
        String message=term.title()+" · "+input.code()+" · "+input.name().strip();
        record(actor,"安排开课",message+" · "+owner);
        inbox.notify("TEACHER",input.teacherId(),"已分配课程 · "+message,"home","assignment-"+courseId);
        return courseId;
    }

    private record Section(String termId, BigDecimal credits, int revision, int capacity) {}

    private Section section(String courseId) {
        return db.query("SELECT term_id,credits,revision,capacity FROM campus_offering WHERE course_id=?",
                (rs,i) -> new Section(rs.getString(1),rs.getBigDecimal(2),rs.getInt(3),rs.getInt(4)),courseId)
                .stream().findFirst().orElse(null);
    }

    // Undrawn applications remain historical evidence once the term ends. No draw is possible then.
    private boolean pendingLottery(String courseId) {
        return count("""
                SELECT COUNT(*) FROM academic_lottery l JOIN campus_offering o ON o.course_id=l.course_id
                JOIN campus_term t ON t.term_id=o.term_id
                WHERE l.course_id=? AND l.drawn_at IS NULL AND t.ends_on>=?
                """,courseId,LocalDate.now())>0;
    }

    public int editOffering(CurrentUser actor, String courseId, CampusController.OfferingEdit input) {
        guard.lock();
        if (pendingLottery(courseId))
            throw conflict("PRESELECTION","抽签期间不能修改开课信息");
        Section section=section(courseId);
        if (section==null || section.revision()!=input.revision()
                || count("SELECT COUNT(*) FROM course WHERE course_id=? AND owner_teacher_id=?",
                         courseId,input.expectedTeacherId())!=1)
            throw conflict("OFFERING_CHANGED","开课信息已变，请刷新后重试");
        var course=courses.requireOwnedCourseForWrite(input.expectedTeacherId(),courseId);
        TermInfo term=termInfo(section.termId());
        checkWindow(term.end(),input.addOpensOn(),input.addClosesOn(),input.dropClosesOn());
        int capacity=input.capacity()==null?section.capacity():input.capacity().intValueExact();
        String capacityChange="";
        if (capacity!=section.capacity()) {
            if (term.end().isBefore(Times.now().toLocalDate()))
                throw conflict("TERM_CLOSED","学期已结束，不能调整选课容量");
            checkCapacity(courseId,capacity);
            capacityChange=" · 选课容量 "+section.capacity()+" → "+capacity+" 人";
        }
        String name=input.name();
        if (!course.getName().equals(name) || !course.getCode().equals(input.code())) {
            teachingPolicy.requireIdentityEdit();
            courses.requireNoHistory(courseId);
            if (count("SELECT COUNT(*) FROM result_required WHERE subject_code=?",course.getCode())>0)
                throw conflict("REQUIRED_SUBJECT","科目已纳入培养清单，请保留原课程名称和代码");
            if (term.end().isBefore(Times.now().toLocalDate()))
                throw conflict("TERM_CLOSED","学期已结束，请保留原课程名称和代码");
            if (!course.getCode().equals(input.code())) {
                checkSection(section.termId(),input.code(),input.expectedTeacherId(),name,section.credits());
            } else if (count("SELECT COUNT(*) FROM campus_offering WHERE term_id=? AND subject_code=? AND course_id<>?",
                    section.termId(),input.code(),courseId)>0) {
                throw conflict("SECTION_MISMATCH","请保持平行班的课程名称一致");
            }
            // course.code remains the unique, immutable internal section reference after assignment.
            db.update("UPDATE course SET name=? WHERE course_id=?",name,courseId);
        }
        // A capacity-only edit must not reissue a reminder already read by the student.
        db.update("""
                DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND event_key=? AND EXISTS (
                  SELECT 1 FROM campus_offering WHERE course_id=? AND
                  (COALESCE(add_closes_on,?)<>? OR COALESCE(add_opens_on,?)<>? OR subject_code<>?))
                ""","due-add-"+courseId,courseId,term.end(),input.addClosesOn()==null?term.end():input.addClosesOn(),
                LocalDate.of(1899,1,1),input.addOpensOn()==null?LocalDate.of(1899,1,1):input.addOpensOn(),input.code());
        if (db.update("""
                UPDATE campus_offering SET subject_code=?,capacity=?,add_opens_on=?,add_closes_on=?,drop_closes_on=?,
                    revision=revision+1 WHERE course_id=? AND revision=?
                """,input.code(),capacity,input.addOpensOn(),input.addClosesOn(),input.dropClosesOn(),courseId,input.revision())!=1)
            throw conflict("OFFERING_CHANGED","开课信息已变，请刷新后重试");
        record(actor,"修改开课",courseId+" · "+course.getCode()+" "+course.getName()+" → "+input.code()+" "+name+capacityChange
                +" · 开放 "+(input.addOpensOn()==null?"立即":input.addOpensOn())
                +" · 选课截止 "+(input.addClosesOn()==null?term.end():input.addClosesOn())
                +" · 退课截止 "+(input.dropClosesOn()==null?term.end():input.dropClosesOn()));
        inbox.notify("TEACHER",input.expectedTeacherId(),"开课信息已更新 · "+term.title()+" · "+input.code()+" · "+name+capacityChange,
                "enroll","offering-"+courseId+"-"+(input.revision()+1));
        guard.afterRemoval(courseId);
        return input.revision()+1;
    }

    public void handoff(CurrentUser actor,String courseId,CampusController.Handoff input) {
        guard.lock();
        if (input.from().equals(input.to())) throw conflict("SAME_OWNER","请选择另一位接任教师");
        String before=teacher(input.from(),true);
        String after=teacher(input.to(),false);
        var course=courses.requireOwnedCourseForWrite(input.from(),courseId);
        Section section=section(courseId);
        if (section!=null)
            checkSection(section.termId(),course.getCode(),input.to(),course.getName(),section.credits());
        if (count("SELECT COUNT(*) FROM academic_request WHERE course_id=? AND open_key IS NOT NULL AND kind IN ('MOVE','CANCEL','EXTRA','DEFER')",
                courseId)>0) throw conflict("APPLICATION_PENDING","请先办结本课的审批再交接");
        if (pendingLottery(courseId))
            throw conflict("PRESELECTION","请先完成抽签再交接");
        guard.checkHandoff(courseId,input.to());
        if (db.update("UPDATE course SET owner_teacher_id=? WHERE course_id=? AND owner_teacher_id=?",
                input.to(),courseId,input.from())!=1) throw conflict("STALE","课程归属已变化，请刷新");
        db.update("UPDATE campus_offering SET revision=revision+1 WHERE course_id=?",courseId);
        record(actor,"授课交接",course.getCode()+" · "+before+" → "+after);
        inbox.teachingTransfer(courseId,input.from(),input.to());
        String key="handoff-"+id();
        inbox.notify("TEACHER",input.to(),"已接任《"+course.getName()+"》，请核对课表和班级。","home",key);
        inbox.notify("TEACHER",input.from(),"《"+course.getName()+"》已交接。","home",key);
    }

    public void release(CurrentUser actor, String classId, String faculty, String major, int year) {
        guard.lock();
        if (db.update("DELETE FROM campus_program WHERE class_id=? AND faculty=? AND major=? AND entry_year=?",
                classId,faculty,major,year)!=1) throw conflict("PROGRAM_CHANGED","专业归属已更新，请刷新");
        record(actor,"解除班级归属",classId+" · "+faculty+" · "+major+" · "+year);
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
