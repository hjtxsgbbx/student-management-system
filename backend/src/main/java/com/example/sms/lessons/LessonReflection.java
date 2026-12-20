package com.example.sms.lessons;

import com.example.sms.common.Times;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import static com.example.sms.lessons.LessonAccess.View;
import static com.example.sms.lessons.LessonMaterial.*;
import static com.example.sms.lessons.LessonStudy.*;

@Repository
class LessonReflection {
    private final JdbcTemplate db;
    private final LessonAccess access;

    LessonReflection(JdbcTemplate db, LessonAccess access) {
        this.db = db;
        this.access = access;
    }

    record Setting(int question, Question challenge, Integer days) {}
    record Plan(int question, Question challenge, int days, int version, OffsetDateTime repliedAt,
                OffsetDateTime opensAt) {}
    record Track(OffsetDateTime firstAt, OffsetDateTime lastAt, OffsetDateTime foldedAt, OffsetDateTime repliedAt,
                 OffsetDateTime opensAt, Question challenge, int version, String first, String last, int tries,
                 OffsetDateTime solvedAt, OffsetDateTime smoothedAt) {}

    static OffsetDateTime time(ResultSet r, String column) throws SQLException {
        LocalDateTime value=r.getObject(column,LocalDateTime.class);
        return value==null ? null : Times.of(value);
    }

    List<Plan> plans(String id) {
        return db.query("""
                SELECT * FROM lesson_followup WHERE session_id=? ORDER BY question_no
                """, (r,i) -> new Plan(r.getInt("question_no"),access.decode(r.getString("challenge"),Question.class),
                r.getInt("delay_days"),r.getInt("version"),time(r,"replied_at"),time(r,"opens_at")),id);
    }

    // Saving a class reply without editing its questions must not restart the waiting period.
    void publish(View v, String reply, List<Setting> settings, int revision) {
        if (reply.isBlank()) return; // Withdrawing hides both tasks until the teacher responds again.
        Map<Integer,Setting> changes=new HashMap<>();
        if (settings!=null) for (Setting s:settings) {
            if (s==null || s.question<1 || s.question>2 || changes.put(s.question,s)!=null) {
                throw invalid("每道原题最多设置一次回访");
            }
        }
        var existing=plans(v.id());
        var now=Times.now();
        for (int n : List.of(1,2)) {
            Plan old=existing.stream().filter(p->p.question==n).findFirst().orElse(null);
            Setting setting=changes.get(n);
            Question task=old==null?null:old.challenge;
            int days=old==null?2:old.days;
            if (setting!=null) {
                task=setting.challenge==null?null:setting.challenge.checked(true);
                days=setting.days==null?2:setting.days;
                if (days<0 || days>30) throw invalid("回访等待天数应在 0 至 30 之间");
            }
            if (task!=null) {
                for (Question original:v.page().live().questions()) {
                    if (task.prompt().equals(original.prompt())) throw invalid("回访请换一道新题");
                }
            }
            boolean changed=old==null || !Objects.equals(task,old.challenge) || days!=old.days;
            if (changed && old!=null && db.queryForObject("""
                    SELECT COUNT(*) FROM lesson_reflection WHERE session_id=? AND question_no=? AND tries>0
                    """,Integer.class,v.id(),n)>0) throw conflict("这道回访题已有作答，不能替换题目或更改开放时间");
            LocalDateTime opens=task==null?null:changed?now.plusDays(days):old.opensAt.toLocalDateTime();
            if (old==null) {
                db.update("""
                        INSERT INTO lesson_followup(session_id,question_no,version,replied_at,challenge,delay_days,opens_at)
                        VALUES (?,?,?,?,?,?,?)
                        """,v.id(),n,revision,now,access.encode(task),days,opens);
            } else {
                db.update("""
                        UPDATE lesson_followup SET version=?,replied_at=?,challenge=?,delay_days=?,opens_at=?
                        WHERE session_id=? AND question_no=?
                        """,changed ? revision : old.version,reply.equals(v.page().reply())?old.repliedAt.toLocalDateTime():now,
                        access.encode(task),days,opens,v.id(),n);
            }
        }
    }

    List<Track> mine(View v, State state, OffsetDateTime now) {
        var plans=v.page().reply().isBlank() ? List.<Plan>of() : plans(v.id());
        Map<Integer,Track> tracks=new HashMap<>();
        db.query("""
                SELECT * FROM lesson_reflection WHERE session_id=? AND student_id=? AND roster_version=?
                """,r -> {
            int n=r.getInt("question_no");
            tracks.put(n,new Track(time(r,"first_at"),time(r,"last_at"),time(r,"folded_at"),null,null,null,0,
                    r.getString("first_choice"),r.getString("last_choice"),r.getInt("tries"),
                    time(r,"solved_at"),time(r,"smoothed_at")));
        },v.id(),v.seat().student(),v.seat().version());
        return List.of(1,2).stream().map(n -> {
            var old=tracks.getOrDefault(n,new Track(null,null,null,null,null,null,0,null,null,0,null,null));
            var plan=plans.stream().filter(p->p.question==n).findFirst().orElse(null);
            boolean folded=state.answers().get(n-1).folded();
            boolean assigned=plan!=null && (folded || old.tries>0) && plan.challenge!=null;
            boolean ready=assigned && !now.isBefore(plan.opensAt);
            return new Track(old.firstAt,old.lastAt,old.foldedAt,plan==null?null:plan.repliedAt,
                    assigned?plan.opensAt:null,ready?plan.challenge.forStudent(old.tries>0):null,
                    assigned?plan.version:0,old.first,old.last,old.tries,old.solvedAt,old.smoothedAt);
        }).toList();
    }

    // The caller holds the course and session locks and has checked the seat and progress versions.
    void revisit(View v, State state, Action request) {
        int n=request.question();
        var now=Times.now();
        var track=mine(v,state,Times.of(now)).get(n-1);
        if (!state.answers().get(n-1).folded() || track.challenge==null ||
                !Objects.equals(request.followVersion(),track.version)) throw conflict("回访未开放或题目已更新，请刷新核对");
        if ("SMOOTH".equals(request.action())) {
            if (track.solvedAt==null || track.smoothedAt!=null) throw conflict("请先独立答对回访题");
            db.update("""
                    UPDATE lesson_reflection SET smoothed_at=?
                    WHERE session_id=? AND student_id=? AND roster_version=? AND question_no=?
                    """,now,v.id(),v.seat().student(),v.seat().version(),n);
            return;
        }
        choice(request.choice());
        if (track.solvedAt!=null) throw conflict("已经答对这道回访题");
        Question task=plans(v.id()).stream().filter(p->p.question==n).findFirst().orElseThrow().challenge;
        ensure(v,n);
        db.update("""
                UPDATE lesson_reflection SET first_choice=COALESCE(first_choice,?),last_choice=?,tries=tries+1,solved_at=?
                WHERE session_id=? AND student_id=? AND roster_version=? AND question_no=?
                """,request.choice(),request.choice(),task.answer().equals(request.choice())?now:null,
                v.id(),v.seat().student(),v.seat().version(),n);
    }

    private void ensure(View v, int n) {
        db.update("""
                INSERT INTO lesson_reflection(session_id,student_id,roster_version,question_no)
                VALUES(?,?,?,?) ON DUPLICATE KEY UPDATE tries=tries
                """,v.id(),v.seat().student(),v.seat().version(),n);
    }

    void record(View v, Action request, boolean initial) {
        int n=request.question();
        ensure(v,n);
        var now=Times.now();
        if ("FOLD".equals(request.action())) {
            int changed=db.update("""
                    UPDATE lesson_reflection SET folded_at=? WHERE session_id=? AND student_id=? AND roster_version=?
                    AND question_no=? AND smoothed_at IS NULL
                    """,request.folded()?now:null,v.id(),v.seat().student(),v.seat().version(),n);
            if (changed!=1) throw conflict("本题已经抚平折角");
        } else {
            db.update("""
                    UPDATE lesson_reflection SET first_at=CASE WHEN ?=1 THEN ? ELSE first_at END,last_at=?
                    WHERE session_id=? AND student_id=? AND roster_version=? AND question_no=?
                    """,initial?1:0,now,now,v.id(),v.seat().student(),v.seat().version(),n);
        }
    }
}
