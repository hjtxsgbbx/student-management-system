package com.example.sms.campus;

import com.example.sms.auth.CurrentUser;
import com.example.sms.common.Role;
import com.example.sms.common.Times;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly = true, isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
public class CampusDashboard {
    private final JdbcTemplate db;
    private final CampusInbox inbox;

    private final OfficeQueries office;

    public CampusDashboard(JdbcTemplate db, CampusInbox inbox, OfficeQueries office) {
        this.db=db;
        this.inbox=inbox;
        this.office=office;
    }

    public Map<String,Object> history(String kind,String q,java.time.LocalDate start,java.time.LocalDate end,int page,int size) {
        return office.history(kind,q,start,end,page,size);
    }

    public Map<String,Object> overview(CurrentUser user,String termId,String courseId,String category,
                                       int page,int size,java.time.LocalDate day) {
        Map<String,Object> data=new LinkedHashMap<>();
        data.put("today",Times.now().toLocalDate());
        data.put("notices",inbox.list(user));
        data.put("unread",inbox.unread(user));
        data.put("terms",db.queryForList("SELECT * FROM campus_term ORDER BY starts_on DESC"));
        boolean admin=user.role()==Role.ADMIN;
        if (admin) {
            office.overview(data,termId,courseId,category,page,size,day);
            data.put("staff",db.queryForList("""
                    SELECT t.teacher_id,t.name,t.department,t.login_name,h.disabled_at,
                        (SELECT COUNT(*) FROM course c WHERE c.owner_teacher_id=t.teacher_id) AS assigned_count
                    FROM teacher t LEFT JOIN campus_hold h ON h.teacher_id=t.teacher_id
                    ORDER BY t.created_at DESC,t.name,t.teacher_id
                    """));
            data.put("students",db.queryForObject("SELECT COUNT(*) FROM student",Integer.class));
            data.put("classes",db.queryForObject("SELECT COUNT(*) FROM school_class",Integer.class));
            return data;
        }
        String scope=user.isTeacher() ? " WHERE c.owner_teacher_id=? " :
                " WHERE EXISTS (SELECT 1 FROM course_member me WHERE me.course_id=c.course_id AND me.student_id=?) ";
        Object[] args={user.userId()};
        data.put("courses",db.queryForList("""
                SELECT c.course_id,c.name,COALESCE(o.subject_code,c.code) AS code,
                    c.cover_key,c.owner_teacher_id,t.name AS teacher_name,
                    o.subject_code,o.credits,o.capacity,o.term_id,p.title AS term_title,p.starts_on,p.ends_on,
                    o.add_opens_on,o.add_closes_on,o.drop_closes_on,o.revision,
                    (SELECT COUNT(*) FROM course_member m WHERE m.course_id=c.course_id) AS members,
                    (SELECT COUNT(*) FROM scoresheet sh WHERE sh.course_id=c.course_id AND sh.status='DRAFT') AS drafts
                FROM course c LEFT JOIN teacher t ON c.owner_teacher_id=t.teacher_id
                LEFT JOIN campus_offering o ON c.course_id=o.course_id
                LEFT JOIN campus_term p ON p.term_id=o.term_id
                """+scope+" ORDER BY p.starts_on DESC,c.created_at DESC,c.course_id", args));
        data.put("sessions",db.queryForList("""
                SELECT se.session_id,se.course_id,se.session_date,se.starts_at,se.ends_at,se.kind,
                    r.name AS room,r.capacity AS room_capacity,c.name AS course_name,
                    EXISTS(SELECT 1 FROM lesson_page lp WHERE lp.session_id=se.session_id
                           AND lp.course_id=se.course_id AND lp.is_published=1) AS has_lesson
                FROM campus_session se JOIN course c ON c.course_id=se.course_id
                JOIN campus_room r ON r.room_id=se.room_id
                """+scope+" ORDER BY se.session_date,se.starts_at,se.session_id",args));
        if (!user.isStudent()) {
            data.put("exceptions",db.queryForList("""
                    SELECT c.course_id,c.name AS course_name,m.joined_class_name AS class_name,
                           s.sno,s.name AS student_name,ss.scoresheet_id,t.name AS owner_name
                    FROM scoresheet ss JOIN course c ON c.course_id=ss.course_id
                    JOIN course_member m ON m.group_id=ss.group_id
                    JOIN teacher t ON t.teacher_id=c.owner_teacher_id
                    JOIN student s ON s.student_id=m.student_id
                    LEFT JOIN score g ON g.scoresheet_id=ss.scoresheet_id AND g.student_id=m.student_id
                    WHERE ss.status='CONFIRMED' AND g.score IS NULL
                      AND NOT EXISTS (SELECT 1 FROM result_component rc WHERE rc.scoresheet_id=ss.scoresheet_id
                      AND rc.student_id=m.student_id AND rc.exam_state IN ('ABSENT','DEFERRED'))
                    AND c.owner_teacher_id=? ORDER BY c.course_id,s.sno
                    """,args));
        }
        return data;
    }

    public Map<String,Object> directory(String q, int page, int size) {
        String query=q.strip();
        if (query.length()>100) query=query.substring(0,100);
        String from = """
                FROM student s LEFT JOIN school_class c ON c.class_id=s.class_id
                WHERE LOCATE(?,s.sno)>0 OR LOCATE(?,s.name)>0 OR LOCATE(?,c.name)>0
                """;
        int total = db.queryForObject("SELECT COUNT(*) " + from,Integer.class,query,query,query);
        PageWindow window = PageWindow.of(page,size,total);
        var students=db.queryForList("SELECT s.student_id,s.sno,s.name,s.class_id,c.name AS class_name "
                + from + " ORDER BY s.sno,s.student_id LIMIT ? OFFSET ?",query,query,query,size,window.offset());
        return Map.of("total",total,"page",window.page(),"size",size,"classes",db.queryForList("""
                SELECT c.class_id,c.name,p.faculty,p.major,p.entry_year,
                    (SELECT COUNT(*) FROM student s WHERE s.class_id=c.class_id) AS members
                FROM school_class c LEFT JOIN campus_program p ON c.class_id=p.class_id ORDER BY c.name
                """),"students",students);
    }
}
