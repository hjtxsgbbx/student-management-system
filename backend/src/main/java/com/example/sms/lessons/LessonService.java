package com.example.sms.lessons;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.LiveUpdates;
import com.example.sms.common.Times;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import static com.example.sms.lessons.LessonAccess.*;
import static com.example.sms.lessons.LessonMaterial.*;

@Service
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
class LessonService {
    private final JdbcTemplate db;
    private final LessonAccess access;
    private final LessonStudy study;
    private final LessonWork work;

    private final LessonReflection reflection;
    private final LessonGrowth archive;
    private final LiveUpdates updates;

    LessonService(JdbcTemplate db, LessonAccess access, LessonStudy study, LessonWork work,
                  LessonReflection reflection, LessonGrowth archive, LiveUpdates updates) {
        this.reflection=reflection;
        this.archive=archive;
        this.updates=updates;
        this.db = db;
        this.access = access;
        this.study = study;
        this.work = work;
    }

    record Edit(Integer revision, Integer sessionVersion, String action, LessonMaterial material, String reply,
                List<LessonReflection.Setting> followUps) {}
    record TeacherPage(int revision, int sessionVersion, boolean published, LessonMaterial draft,
                       LessonMaterial live, String reply, List<LessonStudy.Summary> summary,
                       List<LessonReflection.Plan> followUps, long stamp) {}
    record StudentPage(int revision, int sessionVersion, String rosterVersion, int progressVersion,
                       LessonMaterial material, List<LessonStudy.Answer> answers, String reply,
                       String assignmentDraft, List<LessonWork.Work> work, List<LessonReflection.Track> reflections,
                       OffsetDateTime serverTime, long stamp) {}

    public LessonGrowth.Archive growth(String term) {
        return archive.read(term);
    }

    public List<LessonWork.Work> history(String sessionId,String workId) {
        AuthContext.requireTeacher();
        return work.history(access.view(sessionId,false),workId);
    }

    private long stamp() {
        return updates.current(AuthContext.require()).lessons();
    }

    public Index index(String courseId) {
        return access.index(courseId,stamp());
    }

    public Object detail(String id) {
        View v = access.view(id,false);
        return v.seat()==null ? teacherPage(v) : studentPage(v);
    }

    private TeacherPage teacherPage(View v) {
        Page p = v.page();
        return new TeacherPage(p.revision(),v.session().version(),p.visible(),p.draft(),p.live(),
                p.reply(),study.summary(v),reflection.plans(v.id()),stamp());
    }

    private StudentPage studentPage(View v) {
        var state = study.read(v);
        var now = Times.of(Times.now());
        return new StudentPage(v.page().publication(),v.session().version(),Long.toString(v.seat().version()),
                state.version(),v.page().live().forStudent(state.answers()),state.answers(),v.page().reply(),
                state.draft(),work.mine(v),reflection.mine(v,state,now),now,stamp());
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public TeacherPage edit(String id, Edit request) {
        AuthContext.requireTeacher();
        View v = access.view(id,true);
        v.check(request.revision,request.sessionVersion);
        Page old = v.page();
        LessonMaterial draft = old.draft(), live = old.live();
        boolean visible = old.visible();
        String reply = old.reply();
        int revision = old.revision()+1, publication = old.publication();
        switch (Objects.toString(request.action,"")) {
            case "DRAFT","PUBLISH" -> {
                boolean publish = "PUBLISH".equals(request.action);
                if (request.material==null) throw invalid("请填写本次课的内容");
                draft = request.material.checked(publish);
                if (publish) {
                    if (live!=null && !live.sameTasks(draft) && db.queryForObject(
                            "SELECT COUNT(*) FROM lesson_study WHERE session_id=?",Integer.class,v.id())>0) {
                        throw conflict("已有学习记录，不能改换原题、选项、答案或作业要求。可调整解析，或复用到其他课次");
                    }
                    if (live!=null && !live.sameTasks(draft)) {
                        reply="";
                        db.update("DELETE FROM lesson_followup WHERE session_id=?",v.id());
                    }
                    live = draft;
                    draft = null;
                    visible = true;
                    publication = revision;
                }
            }
            case "WITHDRAW" -> {
                if (!visible) throw conflict("本节课尚未发布");
                visible = false;
            }
            case "REPLY" -> {
                if (!visible) throw conflict("请先发布本节课");
                reply = clean(request.reply,"给全班的回应",600,false);
                reflection.publish(v,reply,request.followUps,revision);
            }
            default -> throw invalid("不支持的备课操作");
        }
        if (old.revision()==0) {
            db.update("""
                    INSERT INTO lesson_page(session_id,course_id,revision,published_version,is_published,
                        draft_body,public_body,reply) VALUES(?,?,?,?,?,?,?,?)
                    """,v.id(),v.course().id(),revision,publication,visible?1:0,
                    access.encode(draft),access.encode(live),reply);
        } else {
            int changed = db.update("""
                    UPDATE lesson_page SET revision=?,published_version=?,is_published=?,draft_body=?,public_body=?,reply=?
                    WHERE session_id=? AND revision=?
                    """,revision,publication,visible?1:0,access.encode(draft),access.encode(live),reply,v.id(),old.revision());
            if (changed!=1) throw conflict("另一页已经更新了本课，请刷新核对");
        }
        if (!"DRAFT".equals(request.action)) updates.published(v.course().id());
        updates.lesson("TEACHER",v.course().owner());
        return teacherPage(new View(v.course(),v.session(),null,new Page(revision,publication,visible,draft,live,reply)));
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public StudentPage respond(String id, LessonStudy.Action request) {
        AuthContext.requireStudent();
        View v = access.view(id,true);
        String submission = "SUBMIT".equals(request.action()) ? clean(request.text(),"作业",4000,true) : null;
        if ("SAVE_WORK".equals(request.action()) || "SUBMIT".equals(request.action())) work.ensureEditable(v);
        study.apply(v,request);
        if (submission!=null) work.submit(v,submission);
        updates.lesson("STUDENT",v.seat().student());
        if (!"SAVE_WORK".equals(request.action())) updates.lesson("TEACHER",v.course().owner());
        return studentPage(v);
    }

    public LessonWork.Inbox inbox(String id, int page) {
        AuthContext.requireTeacher();
        return work.inbox(access.view(id,false),page);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public LessonWork.Inbox review(String id, String workId, int page, LessonWork.Review request) {
        AuthContext.requireTeacher();
        View v = access.view(id,true);
        String student=work.review(v,workId,request);
        updates.lesson("STUDENT",student);
        updates.lesson("TEACHER",v.course().owner());
        return work.inbox(v,page);
    }
}
