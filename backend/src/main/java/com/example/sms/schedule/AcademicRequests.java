package com.example.sms.schedule;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.schedule.ScheduleProposals.Weekly;
import com.example.sms.schedule.TimetableService.Slot;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import static com.example.sms.schedule.EnrollmentGuard.conflict;
import static com.example.sms.schedule.ScheduleProposals.changed;
import static com.example.sms.schedule.ScheduleProposals.extraKey;
import static com.example.sms.schedule.ScheduleProposals.extraScope;
import static com.example.sms.schedule.ScheduleProposals.requireSlot;
import static com.example.sms.schedule.ScheduleStore.text;

@Service
@Transactional(isolation=Isolation.READ_COMMITTED,rollbackFor=Exception.class)
class AcademicRequests {
    private final JdbcTemplate db;
    private final CampusInbox inbox;
    private final EnrollmentGuard guard;
    private final AcademicRules rules;
    private final ScheduleStore store;
    private final TimetableService timetable;
    private final ObjectMapper json;
    private final ScheduleProposals proposals;

    AcademicRequests(JdbcTemplate db, CampusInbox inbox, EnrollmentGuard guard, AcademicRules rules,
                     ScheduleStore store, TimetableService timetable, ObjectMapper json,
                     ScheduleProposals proposals) {
        this.proposals=proposals;
        this.db=db;
        this.inbox=inbox;
        this.guard=guard;
        this.rules=rules;
        this.store=store;
        this.timetable=timetable;
        this.json=json;
    }

    record Application(String kind,String termId,String courseId,String sessionId,Integer sessionVersion,
                       BigDecimal amount,Slot slot,String reason,String evidence,
                       Integer expectedRevision,String expectedCode,String replaceCourseId,String expectedSourceRosterVersion,
                       JsonNode weeklyStarts,String retryOf) {}
    record Decision(String action,Integer version,String note) {}
    private record SwitchProposal(String courseId,String rosterVersion,String teacherId,int revision) {}
    private record Target(String term,String course,String teacher,Integer version,String title,String scope,
                          SwitchProposal source,String submittedName,String submittedCode) {}
    private record Pending(String kind,String actor,String role,String term,String course,String session,Integer version,
                           String teacher,BigDecimal amount,String slot,String status,int revision,String summary,String openKey,String requestId) {}

    private record Lesson(String course,String kind,int version,LocalDate date,LocalTime time,boolean frozen,
                          LocalTime end,String room,boolean archivedLeave) {
        void requireCancellable() {
            if (archivedLeave)
                throw conflict("LEAVE_ARCHIVED","该课次有已归档的请假记录，须保留原课次，不能停课。可申请调课。");
        }

        void requireChange(Slot proposal) {
            if (new Slot(course,room,date,time,end).equals(proposal))
                throw conflict("NO_SCHEDULE_CHANGE","新安排与原课表相同，请修改日期、时间或教室。");
        }
    }

    private Lesson lesson(String session) {
        return db.query("""
                SELECT s.course_id,s.kind,s.version,s.session_date,s.starts_at,s.roll_taken,
                  (SELECT COUNT(*) FROM campus_attendance a WHERE a.session_id=s.session_id),s.ends_at,s.room_id,
                  EXISTS (SELECT 1 FROM campus_leave_archive v WHERE v.session_id=s.session_id)
                FROM campus_session s WHERE s.session_id=?
                """,(r,n)->new Lesson(r.getString(1),r.getString(2),r.getInt(3),r.getObject(4,LocalDate.class),
                r.getObject(5,LocalTime.class),r.getBoolean(6)||r.getInt(7)>0,
                r.getObject(8,LocalTime.class),r.getString(9),r.getBoolean(10)),session).stream().findFirst()
                .orElseThrow(()->conflict("NO_SESSION","课次已不存在，请刷新"));
    }

    private String term(String course) {
        return db.queryForObject("SELECT term_id FROM campus_offering WHERE course_id=?",String.class,course);
    }

    private void validateCredit(String student,String term,BigDecimal amount) {
        var balance=rules.current(student,term);
        if (!AcademicRules.validAmount(amount) || balance.effective()==null || amount.compareTo(balance.effective())<=0
                || db.queryForObject("SELECT COUNT(*) FROM campus_term WHERE term_id=? AND ends_on>=?",
                        Integer.class,term,LocalDate.now())==0) {
            throw conflict("CREDIT_LIMIT","请为未结束且设有上限的学期填写更高的总学分上限，最多 999 学分");
        }
    }

    private SwitchProposal switchProposal(String student,String course,String replacing) {
        if (replacing==null) return null;
        var source=store.switchSources(student,List.of(course)).get(course);
        LocalDate today=LocalDate.now();
        if (source==null || !source.courseId().equals(replacing) || today.isAfter(source.dropClosesOn())
                || source.addOpensOn()!=null && today.isBefore(source.addOpensOn()))
            throw conflict("SWITCH_CHANGED","原班已变化或不在退课期，请返回选课页重新核对");
        return new SwitchProposal(replacing,source.rosterVersion(),source.sourceTeacherId(),offeringRevision(replacing));
    }

    private int conflictBasis(String student,String course,SwitchProposal source) {
        var seats=guard.seats(course,student);
        seats.requireOpen(false);
        String raw=guard.rawClash(course,student,source==null?"":source.courseId);
        if (seats.joined() || !rules.current(student,term(course)).allowConflict() ||
                !AcademicRules.TIME_CONFLICT.equals(raw) ||
                !AcademicRules.TIME_CONFLICT.equals(rules.check(course,student,raw,source!=null))) {
            throw conflict("NO_CONFLICT","仅可为允许例外且有时间冲突的未选课程申请，不能重复申请已通过的例外");
        }
        return offeringRevision(course);
    }

    private int offeringRevision(String course) {
        return db.queryForObject("SELECT revision FROM campus_offering WHERE course_id=?",Integer.class,course);
    }

    private Target target(Application a,CurrentUser user) {
        String actor=user.userId();
        if ("CREDIT".equals(a.kind)) {
            validateCredit(actor,a.termId,a.amount);
            String name=db.queryForObject("SELECT title FROM campus_term WHERE term_id=?",String.class,a.termId);
            return new Target(a.termId,null,null,null,name+" · 申请上限 "+a.amount.stripTrailingZeros().toPlainString()+" 学分",
                    a.termId,null,null,null);
        }
        String course=a.courseId;
        Integer version=null;
        Lesson original=null;
        SwitchProposal source=null;
        String summary="", scope=course;
        switch (a.kind) {
            case "MOVE","CANCEL","DEFER" -> {
                var l=lesson(a.sessionId);
                original=l;
                course=l.course;
                version=l.version;
                scope=a.sessionId;
                summary=" · "+l.date+" "+l.time;
                if (!LocalDateTime.of(l.date,l.time).isAfter(Times.now())) throw conflict("SESSION_STARTED","请在开课或开考前申请");
                if ("DEFER".equals(a.kind)) {
                    if (!"EXAM".equals(l.kind) || !store.member(course,actor)) throw AuthContext.forbidden();
                    if (a.sessionVersion!=null && a.sessionVersion!=version.intValue()) throw changed();
                    scope=course;
                    deferralSheet(course,actor);
                    text(a.evidence,"evidence",500);
                } else {
                    if (!"CLASS".equals(l.kind) || !version.equals(a.sessionVersion) || l.frozen) throw changed();
                    if ("MOVE".equals(a.kind)) {
                        summary+=proposed(course,a.slot);
                        l.requireChange(a.slot);
                    }
                }
            }
            case "EXTRA" -> {
                if (a.slot==null) throw changed();
                course=a.slot.courseId();
                if (a.courseId!=null && !a.courseId.equals(course)) throw changed();
                summary=proposed(course,a.slot);
                scope=extraScope(a.slot);
            }
            case "APPEAL" -> {
                summary=db.query("""
                        SELECT c.code,t.title,e.draw_rank FROM academic_entry e
                        JOIN course c ON c.course_id=e.course_id
                        JOIN campus_offering o ON o.course_id=e.course_id
                        JOIN campus_term t ON t.term_id=o.term_id
                        WHERE e.student_id=? AND e.course_id=? AND e.draw_rank IS NOT NULL
                        """,(r,n)->" · 班号 "+r.getString(1)+" · "+r.getString(2)+" · 第 "+r.getInt(3)+" 位",
                        actor,course).stream().findFirst().orElseThrow(()->conflict("NO_DRAW","请先确认本人抽签结果"));
            }
            case "CONFLICT" -> {
                store.course(course);
                new OfferingSnapshot(a.expectedRevision,a.expectedCode,null).verify(db,course,false);
                source=switchProposal(actor,course,a.replaceCourseId);
                if (source!=null) {
                    if (!source.rosterVersion.equals(a.expectedSourceRosterVersion))
                        throw conflict("SWITCH_CHANGED","原班选课记录已变化，请返回选课页重新核对");
                    summary=" · 换班 "+source.courseId+" → "+course;
                }
                version=conflictBasis(actor,course,source);
            }
            default -> throw ValidationEx.field("kind",null,"无效申请类型");
        }
        var c=user.isTeacher()?store.managed(course):store.course(course);
        if ("CANCEL".equals(a.kind)) original.requireCancellable();
        if ("EXTRA".equals(a.kind)) {
            if (a.weeklyStarts!=null && (a.courseId==null || a.expectedRevision==null || a.expectedCode==null))
                throw changed();
            new OfferingSnapshot(a.expectedRevision,a.expectedCode,null).verify(db,course,false);
            // EXTRA, like CONFLICT, targets an offering. A legacy request can only pass at revision zero.
            version=a.expectedRevision==null?0:a.expectedRevision;
        }
        if ("MOVE".equals(a.kind) || "EXTRA".equals(a.kind)) a.slot.requireWithinTerm(c,"新日期");
        String name=db.queryForObject("SELECT name FROM course WHERE course_id=?",String.class,course);
        boolean extra="EXTRA".equals(a.kind);
        return new Target(term(course),course,c.teacherId(),version,c.code()+" · "+name+summary,scope,source,
                extra?name:null,extra?c.code():null);
    }

    private String proposed(String course,Slot slot) {
        requireSlot(course,slot);
        if (!slot.date().atTime(slot.start()).isAfter(Times.now())) throw changed();
        String room=db.queryForList("SELECT name FROM campus_room WHERE room_id=?",String.class,slot.roomId())
                .stream().findFirst().orElseThrow(ScheduleProposals::changed);
        return " → "+slot.date()+" "+slot.start()+"–"+slot.end()+" "+room;
    }

    // The campus lock serializes both forms. Different week counts still share one first lesson.
    private boolean alreadyApplied(String kind,String key) {
        if ("EXTRA".equals(kind))
            return db.queryForObject("""
                    SELECT COUNT(*) FROM academic_request WHERE kind='EXTRA'
                      AND (open_key=? OR LOCATE(?,open_key)=1)
                    """,Integer.class,key,key+"|W")>0;
        return db.queryForObject("SELECT COUNT(*) FROM academic_request WHERE open_key=?",Integer.class,key)>0;
    }

    private static ApiException policyChanged() {
        return conflict("POLICY_CHANGED","本学期无需按周送审，请刷新课表后重新核对排课方式");
    }

    public Map<String,String> apply(Application a) throws JsonProcessingException {
        var u=AuthContext.require();
        guard.lock();
        String kind=text(a.kind,"kind",16);
        boolean staff=Set.of("MOVE","CANCEL","EXTRA").contains(kind);
        if (staff?!u.isTeacher():!u.isStudent()) throw AuthContext.forbidden();
        if (a.weeklyStarts!=null && !"EXTRA".equals(a.kind))
            throw ValidationEx.field("weeklyStarts",null,"仅补课申请可以按周送审");
        if (a.retryOf!=null && a.weeklyStarts==null)
            throw ValidationEx.field("retryOf",null,"仅按周补课可以关联原申请");
        if (u.isStudent() && db.queryForList("SELECT student_id FROM student WHERE student_id=? FOR UPDATE",u.userId()).isEmpty())
            throw AuthContext.forbidden();
        Target t=target(a,u);
        boolean defer="DEFER".equals(kind);
        String status=defer?"TEACHER":"OFFICE";
        String key=kind+"|"+u.userId()+"|"+t.scope;
        if (alreadyApplied(kind,key))
            throw conflict("ALREADY_APPLIED","已有相同申请待处理，请勿重复提交");
        String id=ScheduleStore.id();
        Object proposal=t.source!=null?t.source:staff && !"CANCEL".equals(kind)?a.slot:null;
        String title=t.title;
        if (a.weeklyStarts!=null) {
            int duration=(a.slot.end().toSecondOfDay()-a.slot.start().toSecondOfDay())/60;
            var weekly=new Weekly(a.slot.date(),a.slot.roomId(),duration,a.weeklyStarts,a.retryOf);
            var slots=weekly.expand(t.course);
            if (!slots.get(0).equals(a.slot))
                throw ValidationEx.field("weeklyStarts",null,"首周时间须与第一场安排一致");
            proposals.verifyRetry(a.retryOf,u.userId(),t.term,t.course,t.version,slots);
            var preview=timetable.create(new TimetableService.Batch("CLASS",slots,true));
            timetable.rejectConflicts(preview.conflicts());
            if (preview.approvalRows().size()!=slots.size()) throw policyChanged();
            title+=" · 共 "+slots.size()+" 周，至 "+slots.get(slots.size()-1).date();
            key=extraKey(u.userId(),slots);
            proposal=weekly;
        }
        db.update("""
                INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                  session_id,session_version,teacher_id,amount,proposed_slot,summary,reason,evidence,status,version,
                  open_key,submitted_at,submitted_name,submitted_code)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)
                """,id,kind,u.userId(),u.role().name(),u.name(),t.term,t.course,
                Set.of("MOVE","CANCEL","DEFER").contains(kind)?a.sessionId:null,t.version,t.teacher,
                "CREDIT".equals(kind)?a.amount:null,proposal==null?null:json.writeValueAsString(proposal),
                title,text(a.reason,"reason",500),defer?a.evidence.strip():null,status,key,Times.now(),
                t.submittedName,t.submittedCode);
        inbox.notify(defer?"TEACHER":"ADMIN",defer?t.teacher:null,"有新的教务申请待核对","requests","apply-"+id);
        return Map.of("id",id,"status",status);
    }

    public Map<String,String> decide(String requestedId,Decision input) throws JsonProcessingException {
        var user=AuthContext.require();
        // Acquire the campus lock before locking the application or any affected offering.
        guard.lock();
        var p=db.query("""
                SELECT kind,actor_id,actor_role,term_id,course_id,session_id,session_version,teacher_id,amount,
                       proposed_slot,status,version,summary,open_key,request_id FROM academic_request WHERE request_id=? FOR UPDATE
                """,(r,n)->new Pending(r.getString(1),r.getString(2),r.getString(3),r.getString(4),r.getString(5),
                r.getString(6),r.getObject(7,Integer.class),r.getString(8),r.getBigDecimal(9),r.getString(10),
                r.getString(11),r.getInt(12),r.getString(13),r.getString(14),r.getString(15)),requestedId).stream().findFirst().orElseThrow(ScheduleProposals::changed);
        // MySQL may match a case variant. Use the stored ID in notifications and audit records.
        String id=p.requestId;
        boolean withdraw="WITHDRAW".equals(input.action);
        boolean teacher="TEACHER".equals(p.status);
        if (withdraw) {
            if (!user.userId().equals(p.actor) || !user.role().name().equals(p.role)) throw AuthContext.forbidden();
        } else if (teacher && ScheduleStore.admin(user)) {
            throw conflict("TEACHER_FIRST","请等待任课教师审核");
        } else if (teacher ? !user.isTeacher() || !user.userId().equals(p.teacher) : !ScheduleStore.admin(user)) {
            throw AuthContext.forbidden();
        }
        if (input.version==null || input.version!=p.revision || !(teacher || "OFFICE".equals(p.status))) throw changed();
        String note=withdraw?"本人撤回":text(input.note,"note",500);
        boolean approve="APPROVE".equals(input.action);
        if (!approve && !withdraw && !"REJECT".equals(input.action)) throw ValidationEx.field("action",null,"请选择办理结果");
        String next=withdraw?"WITHDRAWN":!approve?"REJECTED":teacher?"OFFICE":"APPROVED";
        if (teacher && !withdraw) {
            if (!store.course(p.course).teacherId().equals(p.teacher)) throw changed();
            db.update("UPDATE academic_request SET teacher_note=?,teacher_at=? WHERE request_id=?",note,Times.now(),id);
        }
        if ("OFFICE".equals(next)) {
            db.update("UPDATE academic_request SET status='OFFICE',version=version+1 WHERE request_id=?",id);
            inbox.notify("ADMIN",null,"缓考申请已通过教师审核","requests","office-"+id);
        } else {
            if (approve) execute(id,p);
            db.update("""
                    UPDATE academic_request SET status=?,decision=?,reviewed_by=?,decided_at=?,open_key=NULL,version=version+1
                    WHERE request_id=?
                    """,next,note,user.userId(),Times.now(),id);
        }
        inbox.notify(p.role,p.actor,"教务申请进度已更新，请查看办理记录","requests","decision-"+id+"-"+p.revision);
        return Map.of("status",next);
    }

    private void execute(String id,Pending p) throws JsonProcessingException {
        switch (p.kind) {
            case "CREDIT" -> validateCredit(p.actor,p.term,p.amount);
            case "CONFLICT" -> {
                var source=p.slot==null?null:json.readValue(p.slot,SwitchProposal.class);
                if (source!=null && !source.equals(switchProposal(p.actor,p.course,source.courseId)))
                    throw conflict("SWITCH_CHANGED","原班或选课记录已变化，请重新申请");
                if (conflictBasis(p.actor,p.course,source)!=p.version) throw changed();
            }
            case "APPEAL" -> { /* A review conclusion never silently reorders a completed lottery. */ }
            case "DEFER" -> {
                if (lesson(p.session).version!=p.version || !store.course(p.course).teacherId().equals(p.teacher)) throw changed();
                String sheet=deferralSheet(p.course,p.actor);
                db.update("""
                        INSERT INTO result_component(scoresheet_id,student_id,exam_state) VALUES (?,?,'DEFERRED')
                        ON DUPLICATE KEY UPDATE exam_state='DEFERRED'
                        """,sheet,p.actor);
                db.update("UPDATE scoresheet SET version=version+1 WHERE scoresheet_id=?",sheet);
                inbox.notify("TEACHER",p.teacher,"缓考已生效，请刷新录分名单","requests","defer-"+id);
            }
            case "MOVE","CANCEL","EXTRA" -> {
                if (!store.course(p.course).teacherId().equals(p.actor)) throw changed();
                Lesson original=null;
                if ("EXTRA".equals(p.kind)) {
                    // An EXTRA creates sessions. Only a move or cancellation can refer to an existing one.
                    if (!"TEACHER".equals(p.role) || !p.actor.equals(p.teacher) || p.session!=null
                            || !p.term.equals(term(p.course))
                            || offeringRevision(p.course)!=(p.version==null?0:p.version)) throw changed();
                } else {
                    original=lesson(p.session);
                    if (original.frozen || !original.course.equals(p.course) || !"CLASS".equals(original.kind)
                            || p.version==null || original.version!=p.version
                            || !original.date.atTime(original.time).isAfter(Times.now())) throw changed();
                }
                if ("CANCEL".equals(p.kind)) {
                    original.requireCancellable();
                    if (db.update("DELETE FROM campus_session WHERE session_id=? AND version=?",p.session,p.version)!=1)
                        throw changed();
                    guard.afterRemoval(p.course);
                    timetable.changed(p.course);
                } else {
                    var proposal=proposals.readProposal(p.course,p.slot,"EXTRA".equals(p.kind));
                    var slots=proposal.slots();
                    Slot slot=slots.get(0);
                    proposed(p.course,slot);
                    if ("MOVE".equals(p.kind)) {
                        original.requireChange(slot);
                        timetable.move(p.session,new TimetableService.Move(slot,p.version));
                        return;
                    }
                    if (!extraKey(p.actor,slots).equals(p.openKey)) throw changed();
                    if (slots.size()>1) {
                        if (p.version==null) throw changed();
                        proposals.verifyRetry(proposal.retryOf(),p.actor,p.term,p.course,p.version,slots);
                        if (!AcademicRules.approvalRequired(db,p.course)) throw policyChanged();
                    }
                    timetable.scheduleApprovedExtra(id, slots);
                }
                for (String student:db.queryForList("SELECT student_id FROM course_member WHERE course_id=?",String.class,p.course))
                    inbox.notify("STUDENT",student,("EXTRA".equals(p.kind)?"新增补课 · ":"停课 · ")+p.summary,
                            "timetable","schedule-"+id);
            }
            default -> throw changed();
        }
    }

    private String deferralSheet(String course,String student) {
        db.queryForList("SELECT course_id FROM course WHERE course_id=? FOR UPDATE",course);
        return db.queryForList("""
                SELECT sh.scoresheet_id FROM course_member m JOIN scoresheet sh ON sh.group_id=m.group_id
                LEFT JOIN score s ON sh.scoresheet_id=s.scoresheet_id AND s.student_id=m.student_id
                LEFT JOIN result_component r ON r.scoresheet_id=sh.scoresheet_id AND r.student_id=m.student_id
                WHERE m.course_id=? AND m.student_id=? AND sh.status='DRAFT' AND s.score IS NULL AND r.exam_score IS NULL
                  AND (r.exam_state IS NULL OR r.exam_state='REGULAR')
                """,String.class,course,student).stream().findFirst()
                .orElseThrow(()->conflict("DEFER_LOCKED","请确认本人在册、成绩未公布且尚未录入总分或期末分"));
    }
}
