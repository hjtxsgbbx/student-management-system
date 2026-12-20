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

    public record Cursor(long lessons, long grades) {}
    record Recipient(String role,String id) {
        Recipient(CurrentUser user) { this(user.role().name(),user.userId()); }
    }
    static final Cursor EMPTY=new Cursor(0,0);
    private static final String LESSON="""
            INSERT INTO learning_signal(recipient_role,recipient_id,lessons) VALUES (?,?,1)
            ON DUPLICATE KEY UPDATE lessons=lessons+1
            """;

    public void lesson(String role,String id) {
        db.update(LESSON,role,id);
    }

    public void published(String courseId) {
        var ids=db.queryForList("SELECT student_id FROM course_member WHERE course_id=? ORDER BY student_id",
                String.class,courseId);
        if (!ids.isEmpty()) db.batchUpdate(LESSON,ids,250,(ps,id)->{
            ps.setString(1,"STUDENT");
            ps.setString(2,id);
        });
    }

    public void grade(String student) {
        db.update("""
                INSERT INTO learning_signal(recipient_role,recipient_id,grades) VALUES ('STUDENT',?,1)
                ON DUPLICATE KEY UPDATE grades=grades+1
                """,student);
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
            db.query("SELECT recipient_role,recipient_id,lessons,grades FROM learning_signal WHERE recipient_id IN ("+marks+")",
                    r->{result.put(new Recipient(r.getString(1),r.getString(2)),new Cursor(r.getLong(3),r.getLong(4)));},
                    batch.toArray());
        }
        return result;
    }
}
