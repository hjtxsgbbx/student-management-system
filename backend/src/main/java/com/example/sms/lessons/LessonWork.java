package com.example.sms.lessons;

import com.example.sms.auth.AuthContext;
import com.example.sms.campus.PageWindow;
import com.example.sms.common.Times;
import com.example.sms.common.LiveUpdates;
import com.example.sms.auth.AuthContext;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import static com.example.sms.lessons.LessonAccess.*;
import static com.example.sms.lessons.LessonMaterial.*;

@Repository
class LessonWork {
    private final JdbcTemplate db;

    private final LiveUpdates updates;
    LessonWork(JdbcTemplate db, LiveUpdates updates) {
        this.updates=updates;
        this.db = db;
    }

    record Review(Integer revision, Integer sessionVersion, String decision, String feedback) {}
    record Work(String workId, int turn, String text, OffsetDateTime submittedAt,
                String decision, String feedback, OffsetDateTime reviewedAt, String name, String sno) {}
    record Inbox(List<Work> items, int page, int total, int waiting, long stamp) {}

    private static final String COLUMNS = """
            SELECT w.work_id,w.turn_no,w.body,w.submitted_at,w.decision,w.feedback,w.reviewed_at
            """;
    private static final String ACTIVE = """
            FROM lesson_work w JOIN student s ON s.student_id=w.student_id
            JOIN course_member m ON m.student_id=w.student_id AND m.course_id=?
            WHERE w.session_id=? AND w.roster_version=
            """ + SEAT;

    private Work work(ResultSet r, boolean identified) throws SQLException {
        return new Work(r.getString(1),r.getInt(2),r.getString(3),Times.of(r.getObject(4,LocalDateTime.class)),
                r.getString(5),r.getString(6),Times.of(r.getObject(7,LocalDateTime.class)),
                identified ? r.getString(8) : null,identified ? r.getString(9) : null);
    }

    List<Work> mine(View v) {
        return db.query(COLUMNS + """
                FROM lesson_work w WHERE w.session_id=? AND w.student_id=? AND w.roster_version=?
                ORDER BY w.turn_no DESC
                """,(r,i) -> work(r,false),v.id(),v.seat().student(),v.seat().version());
    }

    List<Work> history(View v, String workId) {
        // The selected submission identifies the learner, the admission and the latest permitted turn.
        var items=db.query(COLUMNS + ",s.name,s.sno " + ACTIVE + """
                AND EXISTS (SELECT 1 FROM lesson_work chosen WHERE chosen.work_id=?
                    AND chosen.session_id=w.session_id AND chosen.student_id=w.student_id
                    AND chosen.roster_version=w.roster_version AND chosen.turn_no>=w.turn_no)
                ORDER BY w.turn_no DESC
                """,(r,i) -> work(r,true),v.course().id(),v.id(),workId);
        if (items.isEmpty()) throw missing();
        return items;
    }

    void ensureEditable(View v) {
        var states = db.queryForList("""
                SELECT decision FROM lesson_work WHERE session_id=? AND student_id=? AND roster_version=?
                ORDER BY turn_no DESC LIMIT 1
                """, String.class,v.id(),v.seat().student(),v.seat().version());
        if (!states.isEmpty() && !"RETURNED".equals(states.get(0))) throw conflict("已提交，老师退回后可以修订");
    }

    void submit(View v, String text) {
        int turn = db.queryForObject("""
                SELECT COALESCE(MAX(turn_no),0)+1 FROM lesson_work
                WHERE session_id=? AND student_id=? AND roster_version=?
                """, Integer.class,v.id(),v.seat().student(),v.seat().version());
        db.update("""
                INSERT INTO lesson_work(work_id,session_id,student_id,roster_version,turn_no,body,submitted_at,decision)
                VALUES(?,?,?,?,?,?,?,'WAITING')
                """,UUID.randomUUID().toString().replace("-",""),v.id(),v.seat().student(),v.seat().version(),turn,
                text,Times.now());
    }

    Inbox inbox(View v, int page) {
        String course = v.course().id();
        int[] counts = db.queryForObject("SELECT COUNT(*),SUM(CASE WHEN w.decision='WAITING' THEN 1 ELSE 0 END) "
                + ACTIVE,(r,i) -> new int[]{r.getInt(1),r.getInt(2)},course,v.id());
        PageWindow window = PageWindow.of(page,10,counts[0]);
        var items = db.query(COLUMNS + ",s.name,s.sno " + ACTIVE + """
                ORDER BY CASE WHEN w.decision='WAITING' THEN 0 ELSE 1 END,w.submitted_at DESC,w.work_id
                LIMIT ? OFFSET ?
                """,(r,i) -> work(r,true),course,v.id(),window.size(),window.offset());
        return new Inbox(items,window.page(),counts[0],counts[1],updates.current(AuthContext.require()).lessons());
    }

    String review(View v, String workId, Review request) {
        v.check(request.revision,request.sessionVersion);
        if (!v.page().visible()) throw conflict("请先恢复发布再批改");
        if (!"ACCEPTED".equals(request.decision) && !"RETURNED".equals(request.decision)) {
            throw invalid("请确认通过或退回修订");
        }
        String feedback = clean(request.feedback,"反馈",1000,true);
        String student=db.queryForList("SELECT w.student_id " + ACTIVE + " AND w.work_id=?",
                String.class,v.course().id(),v.id(),workId).stream().findFirst().orElseThrow(LessonMaterial::missing);
        int changed = db.update("""
                UPDATE lesson_work SET decision=?,feedback=?,reviewed_at=?,reviewer_id=?
                WHERE work_id=? AND session_id=? AND decision='WAITING'
                """,request.decision,feedback,Times.now(),AuthContext.requireTeacher().userId(),workId,v.id());
        if (changed!=1) throw conflict("这次提交已有反馈，请刷新核对");
        return student;
    }
}
