package com.example.sms.lessons;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.Times;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.List;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import static com.example.sms.lessons.LessonMaterial.*;

@Repository
class LessonAccess {
    private final JdbcTemplate db;
    private final ObjectMapper json;

    LessonAccess(JdbcTemplate db, ObjectMapper json) {
        this.db = db;
        this.json = json;
    }

    // Same seat generation as CourseMemberMapper. A withdrawal and readmission are not a continuation.
    static final String SEAT = """
            COALESCE((SELECT MAX(e.event_id) FROM roster_event e
                      WHERE e.course_id=m.course_id AND e.student_id=m.student_id),0)
            """;

    record Course(String id, String name, String owner) {}
    record Seat(String student, long version, LocalDateTime joined, String entry) {}
    record Session(String id, String courseId, int version, LocalDate date, LocalTime start, String room) {}
    record Page(int revision, int publication, boolean visible, LessonMaterial draft, LessonMaterial live, String reply) {}
    record View(Course course, Session session, Seat seat, Page page) {
        String id() { return session.id; }
        void check(Integer revision, Integer sessionVersion) {
            int expected = seat == null ? page.revision : page.publication;
            if (!Objects.equals(revision,expected) || !Objects.equals(sessionVersion,session.version)) {
                throw conflict("课次或内容已更新，请刷新核对后再操作");
            }
        }
    }

    private Course course(String courseId, boolean writing) {
        var user = AuthContext.require();
        if (!user.isStudent() && !user.isTeacher()) throw AuthContext.forbidden();
        Course c = db.query("SELECT course_id,name,owner_teacher_id FROM course WHERE course_id=?"
                        + (writing ? " FOR UPDATE" : ""),
                (r,i) -> new Course(r.getString(1),r.getString(2),r.getString(3)),courseId)
                .stream().findFirst().orElseThrow(LessonMaterial::missing);
        if (user.isTeacher() && !c.owner.equals(user.userId())) throw AuthContext.forbidden();
        return c;
    }

    private Seat seat(Course course) {
        var user = AuthContext.require();
        if (user.isTeacher()) return null;
        return db.query("""
                SELECT m.student_id,m.joined_at,ev.event_id,ev.event_type,
                  EXISTS(SELECT 1 FROM roster_event old_seat WHERE old_seat.request_id=ev.request_id
                    AND old_seat.student_id=m.student_id AND old_seat.event_type='LEFT'
                    AND old_seat.course_id<>m.course_id)
                FROM course_member m LEFT JOIN roster_event ev ON ev.event_id=
                """ + SEAT + " WHERE m.course_id=? AND m.student_id=?", (r,i) -> new Seat(
                        r.getString(1),r.getLong(3),r.getObject(2,LocalDateTime.class),
                        r.getBoolean(5) ? "SWITCHED" : Objects.toString(r.getString(4),"JOINED")),
                course.id,user.userId()).stream().findFirst().orElseThrow(AuthContext::forbidden);
    }

    private static final String SLOTS = """
            SELECT s.session_id,s.course_id,s.version,s.session_date,s.starts_at,r.name
            FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
            """;

    private static Session session(java.sql.ResultSet r) throws java.sql.SQLException {
        return new Session(r.getString(1),r.getString(2),r.getInt(3),r.getObject(4,LocalDate.class),
                r.getObject(5,LocalTime.class),r.getString(6));
    }

    View view(String id, boolean writing) {
        String courseId = db.queryForList("SELECT course_id FROM campus_session WHERE session_id=? AND kind='CLASS'",
                String.class,id).stream().findFirst().orElseThrow(LessonMaterial::missing);
        // Follow admission's course lock order. Recheck the session after waiting for a transfer or cancellation.
        Course course = course(courseId,writing);
        Seat seat = seat(course);
        Session s = db.query(SLOTS + " WHERE s.session_id=? AND s.course_id=? AND s.kind='CLASS'"
                        + (writing ? " FOR UPDATE" : ""),(r,i) -> session(r),id,course.id)
                .stream().findFirst().orElseThrow(LessonMaterial::missing);
        Page page = db.query("""
                SELECT revision,published_version,is_published,draft_body,public_body,reply
                FROM lesson_page WHERE session_id=? AND course_id=?
                """, (r,i) -> new Page(r.getInt(1),r.getInt(2),r.getBoolean(3),
                        seat==null ? decode(r.getString(4)) : null,decode(r.getString(5)),r.getString(6)),
                s.id,course.id).stream().findFirst().orElse(new Page(0,0,false,null,null,""));
        if (seat!=null && !page.visible) throw missing();
        return new View(course,s,seat,page);
    }

    record Item(String sessionId, int version, LocalDate date, LocalTime start, LocalTime end, String room, String title, boolean published,
                boolean draft, boolean leave, boolean folded, boolean replied, int tried, String work, LocalDate due) {}
    record Index(String courseId, String name, LocalDate today, LocalTime now, String entry,
                 int priorClasses, List<Item> classes, long stamp) {}

    Index index(String id, long stamp) {
        Course course = course(id,false);
        Seat seat = seat(course);
        String student = seat==null ? "" : seat.student;
        long version = seat==null ? -1 : seat.version;
        String material = seat==null ? "COALESCE(p.public_body,p.draft_body)" : "p.public_body";
        String sql = """
                SELECT s.session_id,s.course_id,s.version,s.session_date,s.starts_at,r.name,
                       %s,p.is_published,p.draft_body IS NOT NULL AS has_draft,
                       a.leave_status,st.fold_one,st.fold_two,p.reply,st.tries_one,st.tries_two,
                       (SELECT w.decision FROM lesson_work w WHERE w.session_id=s.session_id
                          AND w.student_id=st.student_id AND w.roster_version=st.roster_version
                          ORDER BY w.turn_no DESC LIMIT 1),s.ends_at
                FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
                LEFT JOIN lesson_page p ON p.session_id=s.session_id AND p.course_id=s.course_id
                LEFT JOIN campus_attendance a ON a.session_id=s.session_id AND a.student_id=?
                LEFT JOIN lesson_study st ON st.session_id=s.session_id AND st.student_id=? AND st.roster_version=?
                WHERE s.course_id=? AND s.kind='CLASS'
                """.formatted(material) + (seat==null ? "" : " AND p.is_published=1 ") + " ORDER BY s.session_date,s.starts_at,s.session_id";
        var items = db.query(sql,(r,i) -> {
            var slot = session(r);
            LessonMaterial doc = decode(r.getString(7));
            boolean published = r.getBoolean(8);
            return new Item(slot.id,slot.version,slot.date,slot.start,r.getObject(17,LocalTime.class),slot.room,
                    doc==null ? "" : doc.goal(),published,
                    seat==null && r.getBoolean(9),"APPROVED".equals(r.getString(10)),r.getBoolean(11)||r.getBoolean(12),
                    published && !r.getString(13).isEmpty(),(r.getInt(14)>0 ? 1:0)+(r.getInt(15)>0 ? 1:0),
                    r.getString(16),doc==null || doc.dueDays()==null ? null : slot.date.plusDays(doc.dueDays()));
        },student,student,version,course.id);
        int prior = seat==null ? 0 : db.queryForObject("""
                SELECT COUNT(*) FROM campus_session WHERE course_id=? AND kind='CLASS'
                AND (session_date<? OR (session_date=? AND starts_at<?))
                """,Integer.class,course.id,seat.joined.toLocalDate(),seat.joined.toLocalDate(),seat.joined.toLocalTime());
        LocalDateTime now = Times.now();
        return new Index(course.id,course.name,now.toLocalDate(),now.toLocalTime(),
                seat==null ? null : seat.entry,prior,items,stamp);
    }

    String encode(Object data) {
        if (data==null) return null;
        try {
            return json.writeValueAsString(data);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Cannot encode lesson", ex);
        }
    }

    LessonMaterial decode(String data) {
        return decode(data,LessonMaterial.class);
    }

    <T> T decode(String data, Class<T> type) {
        if (data==null) return null;
        try {
            return json.readValue(data,type);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Cannot read lesson", ex);
        }
    }
}
