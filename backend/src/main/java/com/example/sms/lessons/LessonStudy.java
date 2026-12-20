package com.example.sms.lessons;

import com.example.sms.audit.RosterHistory;
import java.util.List;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import static com.example.sms.lessons.LessonAccess.*;
import static com.example.sms.lessons.LessonMaterial.*;

@Repository
class LessonStudy {
    private final JdbcTemplate db;

    private final LessonReflection reflection;

    LessonStudy(JdbcTemplate db, LessonReflection reflection) {
        this.db = db;
        this.reflection = reflection;
    }

    record Action(Integer revision, Integer sessionVersion, String rosterVersion, Integer progressVersion,
                  String action, Integer question, String choice, Boolean folded, String text, Integer followVersion) {}

    record Answer(String first, String last, int tries, boolean folded) {
        Answer() { this(null,null,0,false); }

        Answer respond(Action request) {
            if ("FOLD".equals(request.action)) {
                if (request.folded==null) throw invalid("请指定是否折角");
                return new Answer(first,last,tries,request.folded);
            }
            choice(request.choice);
            return new Answer(tries==0 ? request.choice : first, request.choice, tries+1, folded);
        }
    }

    record State(int version, Answer one, Answer two, String draft) {
        List<Answer> answers() { return List.of(one,two); }
    }

    State read(View v) {
        return db.query("""
                SELECT revision,first_one,last_one,tries_one,fold_one,first_two,last_two,tries_two,fold_two,draft_text
                FROM lesson_study WHERE session_id=? AND student_id=? AND roster_version=?
                """, (r,i) -> new State(r.getInt(1),
                        new Answer(r.getString(2),r.getString(3),r.getInt(4),r.getBoolean(5)),
                        new Answer(r.getString(6),r.getString(7),r.getInt(8),r.getBoolean(9)),r.getString(10)),
                v.id(),v.seat().student(),v.seat().version()).stream().findFirst()
                .orElse(new State(0,new Answer(),new Answer(),""));
    }

    void apply(View v, Action request) {
        v.check(request.revision,request.sessionVersion);
        var seat = v.seat();
        if (!Long.toString(seat.version()).equals(request.rosterVersion)) throw RosterHistory.changed();
        State state = read(v);
        if (!Objects.equals(request.progressVersion,state.version)) throw conflict("进度已变化，请刷新核对最新记录");
        Answer one = state.one;
        Answer two = state.two;
        String draft = state.draft;
        switch (Objects.toString(request.action,"")) {
            case "ANSWER","FOLD" -> {
                if (Objects.equals(request.question,1)) one = one.respond(request);
                else if (Objects.equals(request.question,2)) two = two.respond(request);
                else throw invalid("请选择本节课的一道题");
            }
            case "REVISIT","SMOOTH" -> {
                if (!Objects.equals(request.question,1) && !Objects.equals(request.question,2)) throw invalid("请选择回访题");
                reflection.revisit(v,state,request);
                if ("SMOOTH".equals(request.action)) {
                    if (request.question==1) one=new Answer(one.first,one.last,one.tries,false);
                    else two=new Answer(two.first,two.last,two.tries,false);
                }
            }
            case "SAVE_WORK","SUBMIT" -> {
                if (v.page().live().assignment().isBlank()) throw invalid("本课未布置作业");
                draft = "SUBMIT".equals(request.action) ? "" : clean(request.text,"作业草稿",4000,false);
            }
            default -> throw invalid("不支持的学习操作");
        }
        if (state.version==0) {
            db.update("""
                    INSERT INTO lesson_study(session_id,student_id,roster_version,revision,
                       first_one,last_one,tries_one,fold_one,first_two,last_two,tries_two,fold_two,draft_text)
                    VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?)
                    """,v.id(),seat.student(),seat.version(),one.first,one.last,one.tries,one.folded?1:0,
                    two.first,two.last,two.tries,two.folded?1:0,draft);
        } else {
            int changed = db.update("""
                    UPDATE lesson_study SET revision=revision+1,first_one=?,last_one=?,tries_one=?,fold_one=?,
                       first_two=?,last_two=?,tries_two=?,fold_two=?,draft_text=?
                    WHERE session_id=? AND student_id=? AND roster_version=? AND revision=?
                    """,one.first,one.last,one.tries,one.folded?1:0,two.first,two.last,two.tries,two.folded?1:0,
                    draft,v.id(),seat.student(),seat.version(),state.version);
            if (changed!=1) throw conflict("学习记录已更新，请刷新后重试");
        }
        if ("ANSWER".equals(request.action) || "FOLD".equals(request.action)) {
            reflection.record(v,request,state.answers().get(request.question-1).tries==0);
        }
    }

    record Summary(int members, int answered, Integer missed, Integer folded) {}

    // Never return named attempts. Suppress small groups and the complementary small group.
    private static Integer aggregate(int count, int population) {
        return population<5 || (count>0 && count<3) || (count<population && population-count<3) ? null : count;
    }

    List<Summary> summary(View v) {
        if (v.page().live()==null) return List.of();
        var pair = v.page().live().questions();
        return db.queryForObject("""
                SELECT COUNT(*),COUNT(st.first_one),COUNT(st.first_two),
                       SUM(CASE WHEN st.first_one<>? THEN 1 ELSE 0 END),
                       SUM(CASE WHEN st.first_two<>? THEN 1 ELSE 0 END),
                       SUM(st.fold_one),SUM(st.fold_two)
                FROM course_member m LEFT JOIN lesson_study st ON st.session_id=? AND st.student_id=m.student_id
                AND st.roster_version=
                """ + SEAT + " WHERE m.course_id=?", (r,i) -> {
            int size = r.getInt(1), first = r.getInt(2), second = r.getInt(3);
            return List.of(new Summary(size,first,aggregate(r.getInt(4),first),aggregate(r.getInt(6),size)),
                    new Summary(size,second,aggregate(r.getInt(5),second),aggregate(r.getInt(7),size)));
        },pair.get(0).answer(),pair.get(1).answer(),v.id(),v.course().id());
    }
}
