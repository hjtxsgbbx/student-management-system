package com.example.sms.lessons;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.Times;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import static com.example.sms.lessons.LessonReflection.time;

@Repository
class LessonGrowth {
    private final JdbcTemplate db;
    private final LessonAccess access;

    LessonGrowth(JdbcTemplate db, LessonAccess access) {
        this.db=db;
        this.access=access;
    }

    record Term(String id,String title) {}
    record Question(int number,String prompt,String first,String last,int tries,Boolean initiallyCorrect,
                    Boolean correct,OffsetDateTime firstAt,OffsetDateTime lastAt,boolean folded,OffsetDateTime foldedAt,
                    OffsetDateTime repliedAt,OffsetDateTime opensAt,int revisits,OffsetDateTime solvedAt,
                    OffsetDateTime smoothedAt) {}
    record Submission(int turn,String decision,OffsetDateTime submittedAt,OffsetDateTime reviewedAt,String feedback) {}
    record Entry(String courseId,String course,String sessionId,LocalDate date,String title,String reply,
                 List<Question> questions,List<Submission> work) {}
    record Archive(List<Term> terms,String term,List<Entry> entries,OffsetDateTime serverTime) {}

    // All three reads use the current seat and visibility in the same repeatable-read snapshot.
    private static final String BASE="""
            FROM course_member m JOIN course c ON c.course_id=m.course_id
            JOIN campus_session s ON s.course_id=m.course_id AND s.kind='CLASS'
            JOIN lesson_page p ON p.session_id=s.session_id AND p.course_id=c.course_id AND p.is_published=1
            JOIN lesson_study st ON st.session_id=s.session_id AND st.student_id=m.student_id AND st.roster_version=
            """+LessonAccess.SEAT+"""
            LEFT JOIN campus_offering o ON o.course_id=c.course_id
            LEFT JOIN campus_term t ON t.term_id=o.term_id
            """;
    private static final String FILTER="""
            WHERE m.student_id=? AND COALESCE(t.term_id,'')=?
            """;

    Archive read(String requested) {
        String id=AuthContext.requireStudent().userId();
        List<Term> terms=db.query("""
                SELECT DISTINCT COALESCE(t.term_id,''),COALESCE(t.title,'未归入学期'),t.starts_on
                """+BASE+"""
                WHERE m.student_id=? AND (st.tries_one>0 OR st.tries_two>0 OR st.fold_one=1 OR st.fold_two=1
                  OR EXISTS (SELECT 1 FROM lesson_work w WHERE w.session_id=st.session_id
                    AND w.student_id=st.student_id AND w.roster_version=st.roster_version)
                  OR EXISTS (SELECT 1 FROM lesson_reflection r WHERE r.session_id=st.session_id
                    AND r.student_id=st.student_id AND r.roster_version=st.roster_version AND r.tries>0))
                ORDER BY t.starts_on DESC,1
                """,
                (r,i)->new Term(r.getString(1),r.getString(2)),id);
        String term=requested==null ? (terms.isEmpty()?"":terms.get(0).id) : requested;
        Map<String,Entry> entries=new LinkedHashMap<>();
        db.query("""
                SELECT c.course_id,c.name,s.session_id,s.session_date,p.public_body,p.reply,
                       st.first_one,st.last_one,st.tries_one,st.fold_one,st.first_two,st.last_two,st.tries_two,st.fold_two,
                       q.n,r.first_at,r.last_at,r.folded_at,r.tries,r.solved_at,r.smoothed_at,f.replied_at,f.opens_at
                """+BASE+"""
                CROSS JOIN (SELECT 1 AS n UNION ALL SELECT 2 AS n) q
                LEFT JOIN lesson_reflection r ON r.session_id=st.session_id AND r.student_id=m.student_id
                  AND r.roster_version=st.roster_version AND r.question_no=q.n
                LEFT JOIN lesson_followup f ON f.session_id=st.session_id AND f.question_no=q.n
                """+FILTER+" ORDER BY s.session_date DESC,s.starts_at DESC,s.session_id,q.n",r->{
            String session=r.getString("session_id");
            var doc=access.decode(r.getString("public_body"));
            Entry entry=entries.get(session);
            if (entry==null) {
                entry=new Entry(r.getString("course_id"),r.getString("name"),session,r.getObject("session_date",LocalDate.class),
                        doc.goal(),r.getString("reply"),new ArrayList<>(),new ArrayList<>());
                entries.put(session,entry);
            }
            Question question=question(r,doc,!entry.reply.isBlank());
            if (question!=null) entry.questions.add(question);
        },id,term);
        db.query("""
                SELECT w.session_id,w.turn_no,w.decision,w.submitted_at,w.reviewed_at,w.feedback
                """+BASE+"""
                JOIN lesson_work w ON w.session_id=st.session_id AND w.student_id=m.student_id
                  AND w.roster_version=st.roster_version
                """+FILTER+" ORDER BY w.turn_no DESC",r->{
            Entry entry=entries.get(r.getString("session_id"));
            entry.work.add(new Submission(r.getInt("turn_no"),r.getString("decision"),
                    time(r,"submitted_at"),time(r,"reviewed_at"),r.getString("feedback")));
        },id,term);
        return new Archive(terms,term,entries.values().stream()
                .filter(e->!e.questions.isEmpty() || !e.work.isEmpty()).toList(),Times.of(Times.now()));
    }

    private Question question(ResultSet r,LessonMaterial doc,boolean replied) throws SQLException {
        int number=r.getInt("n");
        String suffix=number==1?"_one":"_two";
        int tries=r.getInt("tries"+suffix);
        boolean folded=r.getBoolean("fold"+suffix);
        int revisits=r.getInt("tries");
        if (tries==0 && !folded && revisits==0) return null;
        var q=doc.questions().get(number-1);
        String first=r.getString("first"+suffix),last=r.getString("last"+suffix);
        return new Question(number,q.prompt(),first,last,tries,tries==0?null:q.answer().equals(first),
                tries==0?null:q.answer().equals(last),time(r,"first_at"),time(r,"last_at"),folded,time(r,"folded_at"),
                replied?time(r,"replied_at"):null,replied && folded?time(r,"opens_at"):null,
                revisits,time(r,"solved_at"),time(r,"smoothed_at"));
    }
}
