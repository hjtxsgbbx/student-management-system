package com.example.sms.common;

import com.example.sms.auth.CurrentUser;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Write in the caller's transaction. Other application nodes see only committed counters. */
@Service
public class LiveUpdates {
    private final JdbcTemplate db;
    public LiveUpdates(JdbcTemplate db) { this.db=db; }

    public record Cursor(long lessons, long grades, long calendar) {}
    record Recipient(String role,String id) {
        Recipient(CurrentUser user) { this(user.role().name(),user.userId()); }
    }
    static final Cursor EMPTY=new Cursor(0,0,0);
    private static final String MARK="""
            INSERT INTO learning_signal(recipient_role,recipient_id,topic,revision) VALUES (?,?,?,1)
            ON DUPLICATE KEY UPDATE revision=revision+1
            """;

    public void lesson(String role,String id) {
        db.update(MARK,role,id,"lessons");
    }

    public void published(String courseId) {
        members(courseId,"lessons");
    }

    public void calendar(String role,String id) {
        db.update(MARK,role,id,"calendar");
    }

    public void timetable(String courseId) {
        members(courseId,"calendar");
        owner(courseId);
    }

    public void owner(String courseId) {
        db.queryForList("SELECT owner_teacher_id FROM course WHERE course_id=?",String.class,courseId)
                .forEach(id->calendar("TEACHER",id));
    }

    private void members(String courseId,String topic) {
        var ids=db.queryForList("SELECT student_id FROM course_member WHERE course_id=? ORDER BY student_id",
                String.class,courseId);
        if (!ids.isEmpty()) db.batchUpdate(MARK,ids,250,(ps,id)->{
            ps.setString(1,"STUDENT");
            ps.setString(2,id);
            ps.setString(3,topic);
        });
    }

    public void grade(String role,String id) {
        db.update(MARK,role,id,"grades");
    }

    public Cursor current(CurrentUser user) {
        var recipient=new Recipient(user);
        return load(List.of(recipient)).getOrDefault(recipient,EMPTY);
    }

    Map<Recipient,Cursor> load(List<Recipient> recipients) {
        var result=new HashMap<Recipient,Cursor>();
        List<String> ids=recipients.stream().map(Recipient::id).distinct().toList();
        for (int i=0;i<ids.size();i+=250) {
            var batch=ids.subList(i,Math.min(i+250,ids.size()));
            String marks=String.join(",",java.util.Collections.nCopies(batch.size(),"?"));
            db.query("""
                    SELECT recipient_role,recipient_id,
                        MAX(CASE WHEN topic='lessons' THEN revision ELSE 0 END),
                        MAX(CASE WHEN topic='grades' THEN revision ELSE 0 END),
                        MAX(CASE WHEN topic='calendar' THEN revision ELSE 0 END)
                    FROM learning_signal WHERE recipient_id IN (
                    """+marks+") GROUP BY recipient_id,recipient_role",
                    r->{result.put(new Recipient(r.getString(1),r.getString(2)),new Cursor(r.getLong(3),r.getLong(4),r.getLong(5)));},
                    batch.toArray());
        }
        return result;
    }
}
