package com.example.sms.schedule;

import com.example.sms.campus.CampusInbox;
import com.example.sms.common.Times;
import java.time.LocalDate;
import java.time.LocalTime;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

/** One short transaction per offering. The same course lock serializes delivery with moves and withdrawals. */
@Component
public class StudentReminders {
    private static final Logger log=LoggerFactory.getLogger(StudentReminders.class);
    private static final String INTERVAL="${app.reminders.interval-millis:60000}";
    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final CampusInbox inbox;
    private final TransactionTemplate tx;
    private String cursor="";

    public StudentReminders(JdbcTemplate db, EnrollmentGuard guard, CampusInbox inbox, PlatformTransactionManager manager) {
        this.db=db;
        this.guard=guard;
        this.inbox=inbox;
        tx=new TransactionTemplate(manager);
        tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    @Scheduled(fixedDelayString=INTERVAL, initialDelayString=INTERVAL)
    public void run() {
        LocalDate today=Times.now().toLocalDate();
        var ids=db.queryForList("""
                SELECT c.course_id FROM course c
                LEFT JOIN campus_offering o ON o.course_id=c.course_id
                LEFT JOIN campus_term t ON t.term_id=o.term_id
                WHERE c.course_id>? AND (COALESCE(o.add_closes_on,t.ends_on) BETWEEN ? AND ?
                OR EXISTS (SELECT 1 FROM campus_session se WHERE se.course_id=c.course_id
                    AND se.kind='EXAM' AND se.session_date BETWEEN ? AND ?))
                ORDER BY c.course_id LIMIT 64
                """,String.class,cursor,today,today.plusDays(1),today,today.plusDays(1));
        cursor=ids.size()<64?"":ids.get(ids.size()-1);
        for (String id:ids) {
            try {
                tx.executeWithoutResult(status->deliver(id));
            } catch (RuntimeException e) {
                log.warn("Reminder delivery rolled back for course {}, retrying next cycle",id,e);
            }
        }
    }

    // One predicate for issuing, retaining and cancelling a deadline. An active ticket is
    // independent of curriculum requirements, including a voluntary repeat after a pass.
    private static final String AUDIENCE = """
                FROM campus_offering o JOIN campus_term t ON t.term_id=o.term_id
                JOIN course c ON c.course_id=o.course_id
                JOIN student s ON s.login_name IS NOT NULL
                WHERE o.course_id=? AND (o.add_opens_on IS NULL OR o.add_opens_on<=?)
                AND COALESCE(o.add_closes_on,t.ends_on) BETWEEN ? AND ?
                AND (EXISTS (SELECT 1 FROM campus_waitlist w WHERE w.course_id=o.course_id
                      AND w.student_id=s.student_id AND w.queued_at>=s.created_at AND w.blocked_reason IS NULL)
                  OR (EXISTS (SELECT 1 FROM result_required rr WHERE rr.class_id=s.class_id AND rr.subject_code=o.subject_code)
                    AND NOT EXISTS (SELECT 1 FROM course_member cm JOIN campus_offering past ON past.course_id=cm.course_id
                      JOIN scoresheet sh ON sh.group_id=cm.group_id AND sh.status='CONFIRMED'
                      JOIN score g ON g.scoresheet_id=sh.scoresheet_id AND g.student_id=cm.student_id
                      WHERE cm.student_id=s.student_id AND past.subject_code=o.subject_code AND g.score>=60)))
                AND NOT EXISTS (SELECT 1 FROM course_member m JOIN campus_offering other ON m.course_id=other.course_id
                    WHERE m.student_id=s.student_id AND other.term_id=o.term_id AND other.subject_code=o.subject_code)
                """;

    static void pruneDeadlines(JdbcTemplate db, String course, LocalDate today, String student) {
        String remove = "DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND event_key=? "
                + "AND recipient NOT IN (SELECT s.student_id "+AUDIENCE+")";
        if (student==null) db.update(remove,"due-add-"+course,course,today,today,today.plusDays(1));
        else db.update(remove+" AND recipient=?","due-add-"+course,course,today,today,today.plusDays(1),student);
    }

    void deliver(String course) {
        guard.lockAdmission(course);
        var now=Times.now();
        LocalDate today=now.toLocalDate(), tomorrow=today.plusDays(1);
        pruneDeadlines(db,course,today,null);
        db.query("SELECT s.student_id,c.name,c.code,COALESCE(o.add_closes_on,t.ends_on) AS deadline "+AUDIENCE+"""
                AND NOT EXISTS (SELECT 1 FROM campus_notice n WHERE n.recipient_role='STUDENT'
                    AND n.recipient=s.student_id AND n.event_key=CONCAT('due-add-',o.course_id))
                """,rs->{
            inbox.notify("STUDENT",rs.getString(1),"《"+rs.getString(2)+"》班号 "+rs.getString(3)+
                    " 选课将于 "+rs.getDate(4)+" 截止，请核对选课与候补状态。","enroll","due-add-"+course);
        },course,today,today,tomorrow);

        db.query("""
                SELECT se.session_id,se.session_date,se.starts_at,c.name,r.name,m.student_id
                FROM campus_session se JOIN course c ON c.course_id=se.course_id
                JOIN campus_room r ON se.room_id=r.room_id JOIN course_member m ON m.course_id=c.course_id
                WHERE se.course_id=? AND se.kind='EXAM' AND se.session_date BETWEEN ? AND ?
                AND (se.session_date>? OR se.starts_at>?)
                AND NOT EXISTS (SELECT 1 FROM campus_notice n WHERE n.recipient_role='STUDENT'
                    AND n.recipient=m.student_id AND n.event_key=CONCAT('due-exam-',se.session_id))
                """,rs->{
            inbox.notify("STUDENT",rs.getString(6),"《"+rs.getString(4)+"》考试将于 "+rs.getDate(2)+" "+
                    rs.getObject(3,LocalTime.class)+" 在"+rs.getString(5)+"举行，请核对考试安排。",
                    "exams","due-exam-"+rs.getString(1));
        },course,today,tomorrow,today,now.toLocalTime());
    }
}
