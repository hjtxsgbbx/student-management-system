package com.example.sms.schedule;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.PageWindow;
import com.example.sms.common.Role;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** One opening represents one teaching cohort. Historical courses have no timetable. */
@Repository
class ScheduleStore {
    private final JdbcTemplate jdbc;
    private final EnrollmentPreviews previews;

    ScheduleStore(JdbcTemplate jdbc, EnrollmentPreviews previews) {
        this.jdbc = jdbc;
        this.previews = previews;
    }

    record Room(String roomId, String name, int capacity) {}
    record Opening(String courseId, String code, String name, String term, LocalDate startsOn,
                   LocalDate endsOn, String teacher, BigDecimal credits, int capacity,
                   int enrolled, int waiting, Integer roomLimit, boolean joined,
                   Integer position, String blockedReason, String termId, LocalDate addOpensOn,
                   LocalDate addClosesOn, LocalDate dropClosesOn, int sessionCount, String sectionCode, int revision, String teacherId,
                   LocalDate preselectThrough, boolean conflictAllowed, boolean conflictApproved, String rosterVersion,
                   boolean canStartLottery) {}
    record Term(String termId, String title) {}
    record SwitchSource(String courseId, String teacher, LocalDate addOpensOn, LocalDate dropClosesOn,
                        String sourceTeacherId, String targetTeacherId, String sectionCode, String rosterVersion) {}
    record Catalog(LocalDate today, List<Opening> courses, List<Term> terms, int page, int size, int total,
                   Map<String, SwitchSource> switchSources, Map<String, EnrollmentPreviews.Preview> previews) {}
    record Meeting(String kind, LocalDate date, LocalTime start, LocalTime end, String roomName) {}
    record Session(String sessionId, String courseId, String kind, LocalDate date, LocalTime start,
                   LocalTime end, String roomId, int version, boolean rollTaken, int pending, boolean hasLeave,
                   boolean hasArchivedLeave) {}
    record Board(LocalDate today, LocalTime localTime, List<Opening> courses, List<Room> rooms, List<Session> sessions) {}

    static boolean admin(CurrentUser user) {
        return user.role() == Role.ADMIN;
    }

    static CurrentUser staff() {
        CurrentUser user = AuthContext.require();
        if (!user.isTeacher() && !admin(user)) throw AuthContext.forbidden();
        return user;
    }

    static String id() {
        return UUID.randomUUID().toString().replace("-", "");
    }

    static String text(String value, String field, int max) {
        String clean = value == null ? "" : value.strip();
        if (clean.isEmpty() || clean.length() > max) {
            throw ValidationEx.field(field, null, "请填写 1 至 " + max + " 个字符");
        }
        return clean;
    }

    private static final String OPENINGS = """
            FROM course c JOIN campus_offering o ON o.course_id=c.course_id
            JOIN campus_term t ON t.term_id=o.term_id JOIN teacher h ON h.teacher_id=c.owner_teacher_id
            """;
    private static final String ORDER = " ORDER BY t.starts_on DESC,t.term_id,o.subject_code,c.course_id";

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Catalog catalog(String termId, String q, String courseId, int page, int size) {
        CurrentUser user = AuthContext.require();
        if (termId.length() > 32) throw ValidationEx.field("termId", null, "无效的学期编号");
        if (q.length() > 100) throw ValidationEx.field("q", null, "关键词请控制在 100 字以内");
        if (courseId.length() > 32) throw ValidationEx.field("courseId", null, "无效的开课编号");
        String filter = OPENINGS + (user.isTeacher() ? " WHERE c.owner_teacher_id=?" : " WHERE 1=1");
        var args = new ArrayList<Object>();
        if (user.isTeacher()) args.add(user.userId());
        var terms = jdbc.query("SELECT DISTINCT t.term_id,t.title,t.starts_on " + filter
                        + " ORDER BY t.starts_on DESC,t.term_id",
                (rs, i) -> new Term(rs.getString(1), rs.getString(2)), args.toArray());
        if (!termId.isEmpty()) {
            filter += " AND o.term_id=?";
            args.add(termId);
        }
        if (!q.isEmpty()) {
            filter += """
                     AND (LOCATE(LOWER(?),LOWER(o.subject_code))>0 OR LOCATE(LOWER(?),LOWER(c.name))>0
                       OR LOCATE(LOWER(?),LOWER(h.name))>0 OR LOCATE(LOWER(?),LOWER(c.course_id))>0
                       OR LOCATE(LOWER(?),LOWER(c.code))>0)
                    """;
            args.addAll(Collections.nCopies(5, q));
        }
        PageWindow window;
        List<String> ids;
        if (!courseId.isEmpty()) {
            // A MySQL collation can match a differently cased ID. Enrollment
            // and its preview must agree on the exact, case-sensitive key.
            args.add(courseId);
            ids = jdbc.queryForList("SELECT c.course_id " + filter + " AND c.course_id=?",
                    String.class, args.toArray()).stream().filter(courseId::equals).toList();
            window = PageWindow.of(page, size, ids.size());
        } else {
            int total = jdbc.queryForObject("SELECT COUNT(*) " + filter, Integer.class, args.toArray());
            window = PageWindow.of(page, size, total);
            args.add(size);
            args.add(window.offset());
            // Page IDs first, so seat/queue/session counts are evaluated only for visible rows.
            ids = jdbc.queryForList("SELECT c.course_id " + filter + ORDER + " LIMIT ? OFFSET ?",
                    String.class, args.toArray());
        }
        LocalDate today = LocalDate.now();
        List<Opening> courses = ids.isEmpty() ? List.of() : openings(user, today,
                "c.course_id IN (" + String.join(",", Collections.nCopies(ids.size(), "?")) + ")", ids.toArray());
        Map<String, SwitchSource> sources = user.isStudent() ? switchSources(user.userId(), ids) : Map.of();
        return new Catalog(today, courses, terms, window.page(), size, window.total(), sources,
                user.isStudent() ? previews.forPage(user.userId(), courses, sources, today) : Map.of());
    }

    // Only targets are page-scoped. The student's original section may be filtered out.
    Map<String, SwitchSource> switchSources(String student, List<String> targets) {
        if (targets.isEmpty()) return Map.of();
        var sources = new HashMap<String, SwitchSource>();
        String ids = String.join(",", Collections.nCopies(targets.size(), "?"));
        jdbc.query("""
                SELECT dest.course_id,src.course_id,h.name,src.add_opens_on,COALESCE(src.drop_closes_on,t.ends_on),
                       c.owner_teacher_id,d.owner_teacher_id,c.code AS section_code,
                       (SELECT COALESCE(MAX(e.event_id),0) FROM roster_event e
                        WHERE e.course_id=src.course_id AND e.student_id=m.student_id) AS roster_version
                FROM campus_offering dest JOIN campus_offering src
                  ON dest.term_id=src.term_id AND UPPER(dest.subject_code)=UPPER(src.subject_code)
                  AND dest.course_id<>src.course_id AND dest.credits=src.credits
                JOIN course_member m ON m.course_id=src.course_id AND m.student_id=?
                JOIN course c ON c.course_id=src.course_id JOIN teacher h ON h.teacher_id=c.owner_teacher_id
                JOIN course d ON d.course_id=dest.course_id
                JOIN campus_term t ON t.term_id=src.term_id
                WHERE dest.course_id IN (%s)
                """.formatted(ids), ps -> {
            ps.setString(1, student);
            for (int i = 0; i < targets.size(); i++) ps.setString(i + 2, targets.get(i));
        }, rs -> {
            sources.put(rs.getString(1), new SwitchSource(rs.getString(2), rs.getString(3),
                    rs.getObject(4, LocalDate.class), rs.getObject(5, LocalDate.class), rs.getString(6), rs.getString(7),
                    rs.getString("section_code"), rs.getString("roster_version")));
        });
        return sources;
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Meeting> meetings(String courseId) {
        if (AuthContext.require().isStudent()) course(courseId);
        else managed(courseId);
        return jdbc.query("""
                SELECT s.kind,s.session_date,s.starts_at,s.ends_at,r.name
                FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
                WHERE s.course_id=? ORDER BY s.session_date,s.starts_at,s.session_id
                """, (rs, i) -> new Meeting(rs.getString(1), rs.getObject(2, LocalDate.class),
                rs.getObject(3, LocalTime.class), rs.getObject(4, LocalTime.class), rs.getString(5)), courseId);
    }

    private List<Opening> openings(CurrentUser user, LocalDate today, String scope, Object[] args) {
        String student = user.isStudent() ? user.userId() : "";
        // Use the term table's spelling for the credit lookup. MySQL can accept a differently cased FK.
        return jdbc.query("""
                SELECT c.course_id,o.subject_code,c.name,t.title,t.starts_on,t.ends_on,h.name,o.credits,o.capacity,
                  (SELECT COUNT(*) FROM course_member m WHERE m.course_id=c.course_id),
                  (SELECT COUNT(*) FROM campus_waitlist w WHERE w.course_id=c.course_id AND w.blocked_reason IS NULL),
                  (SELECT MIN(r.capacity) FROM campus_session s JOIN campus_room r ON r.room_id=s.room_id
                     WHERE s.course_id=c.course_id),
                  (SELECT COUNT(*) FROM course_member m WHERE m.course_id=c.course_id AND m.student_id=?),
                  CASE WHEN q.ticket IS NOT NULL AND q.blocked_reason IS NULL THEN
                    (SELECT COUNT(*) FROM campus_waitlist w WHERE w.course_id=c.course_id
                     AND w.ticket<=q.ticket AND w.blocked_reason IS NULL) END,
                  q.blocked_reason,t.term_id,o.add_opens_on,COALESCE(o.add_closes_on,t.ends_on),
                  COALESCE(o.drop_closes_on,t.ends_on),
                  (SELECT COUNT(*) FROM campus_session s WHERE s.course_id=c.course_id), c.code AS section_code,o.revision,c.owner_teacher_id,
                  (SELECT l.closes_on FROM academic_lottery l WHERE l.course_id=c.course_id AND l.drawn_at IS NULL
                     AND t.ends_on>=?),
                  EXISTS (SELECT 1 FROM academic_policy p WHERE p.term_id=o.term_id AND p.cohort='' AND p.allow_conflict=1),
                  EXISTS (SELECT 1 FROM academic_request ar WHERE ar.actor_id=? AND ar.course_id=c.course_id
                          AND ar.session_version=o.revision AND ar.kind='CONFLICT' AND ar.status='APPROVED'),
                  (SELECT COALESCE(MAX(e.event_id),0) FROM roster_event e
                     WHERE e.course_id=c.course_id AND e.student_id=?) AS roster_version,
                  (?=1 AND t.ends_on>=? AND COALESCE(o.add_closes_on,t.ends_on)>=?
                     AND NOT EXISTS (SELECT 1 FROM campus_waitlist w WHERE w.course_id=c.course_id)
                     AND NOT EXISTS (SELECT 1 FROM academic_lottery l WHERE l.course_id=c.course_id)) AS lottery_available
                """ + OPENINGS + """
                LEFT JOIN campus_waitlist q ON q.course_id=c.course_id AND q.student_id=?
                WHERE
                """ + scope + ORDER,
                ps -> {
                    // The database session may still be on yesterday's date.
                    int index = 1;
                    ps.setString(index++, student);
                    ps.setObject(index++, today);
                    ps.setString(index++, student);
                    ps.setString(index++, student);
                    ps.setInt(index++, admin(user) ? 1 : 0);
                    ps.setObject(index++, today);
                    ps.setObject(index++, today);
                    ps.setString(index++, student);
                    for (Object arg : args) ps.setObject(index++, arg);
                }, (rs, n) -> new Opening(rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4),
                        rs.getObject(5, LocalDate.class), rs.getObject(6, LocalDate.class), rs.getString(7),
                        rs.getBigDecimal(8), rs.getInt(9), rs.getInt(10), rs.getInt(11),
                        rs.getObject(12, Integer.class), rs.getInt(13) > 0, rs.getObject(14, Integer.class), rs.getString(15),
                        rs.getString(16), rs.getObject(17, LocalDate.class), rs.getObject(18, LocalDate.class),
                        rs.getObject(19, LocalDate.class), rs.getInt(20), rs.getString("section_code"),rs.getInt("revision"),rs.getString("owner_teacher_id"),
                        rs.getObject(24,LocalDate.class),rs.getBoolean(25),rs.getBoolean(26),rs.getString("roster_version"),
                        rs.getInt(10)==0 && rs.getBoolean("lottery_available")));
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Board board() {
        CurrentUser user = AuthContext.require();
        String scope = admin(user) ? "1=1"
                : user.isStudent() ? "EXISTS (SELECT 1 FROM course_member m WHERE m.course_id=c.course_id AND m.student_id=?)"
                : "c.owner_teacher_id=?";
        Object[] args = admin(user) ? new Object[0] : new Object[]{user.userId()};
        var now = Times.now();
        LocalDate today = now.toLocalDate();
        List<Opening> courses = openings(user, today, scope, args);
        List<Session> sessions = jdbc.query("""
                SELECT s.session_id,s.course_id,s.kind,s.session_date,s.starts_at,s.ends_at,s.room_id,s.version,s.roll_taken,
                    (SELECT COUNT(*) FROM campus_attendance a WHERE a.session_id=s.session_id AND a.leave_status='PENDING'),
                    EXISTS (SELECT 1 FROM campus_attendance a WHERE a.session_id=s.session_id AND a.leave_status IS NOT NULL),
                    EXISTS (SELECT 1 FROM campus_leave_archive v WHERE v.session_id=s.session_id)
                FROM campus_session s JOIN course c ON c.course_id=s.course_id WHERE
                """ + scope + " ORDER BY s.session_date,s.starts_at,s.session_id",
                (rs, n) -> new Session(rs.getString(1), rs.getString(2), rs.getString(3),
                        rs.getObject(4, LocalDate.class), rs.getObject(5, LocalTime.class),
                        rs.getObject(6, LocalTime.class), rs.getString(7), rs.getInt(8), !user.isStudent() && rs.getBoolean(9),
                        user.isStudent() ? 0 : rs.getInt(10), !user.isStudent() && rs.getBoolean(11),
                        !user.isStudent() && rs.getBoolean(12)), args);
        List<Room> rooms = jdbc.query("SELECT room_id,name,capacity FROM campus_room ORDER BY name",
                (rs, n) -> new Room(rs.getString(1), rs.getString(2), rs.getInt(3)));
        return new Board(today, now.toLocalTime(), courses, rooms, sessions);
    }

    record Course(String id, String code, String teacherId, LocalDate starts, LocalDate ends,
                  int members, LocalDate opens, LocalDate dropCloses) {}

    Course course(String courseId) {
        return jdbc.query("""
                SELECT c.course_id,o.subject_code,c.owner_teacher_id,t.starts_on,t.ends_on,
                (SELECT COUNT(*) FROM course_member m WHERE m.course_id=c.course_id),
                o.add_opens_on,COALESCE(o.drop_closes_on,t.ends_on)
                FROM course c JOIN campus_offering o ON c.course_id=o.course_id
                JOIN campus_term t ON t.term_id=o.term_id WHERE c.course_id=?
                """, (rs, n) -> new Course(rs.getString(1), rs.getString(2), rs.getString(3),
                rs.getObject(4, LocalDate.class), rs.getObject(5, LocalDate.class), rs.getInt(6),
                rs.getObject(7, LocalDate.class), rs.getObject(8, LocalDate.class)), courseId)
                .stream().filter(c -> c.id.equals(courseId)).findFirst()
                .orElseThrow(EnrollmentGuard::noOffering);
    }

    Course managed(String courseId) {
        CurrentUser user = staff();
        Course c = course(courseId);
        if (!admin(user) && !c.teacherId.equals(user.userId())) throw AuthContext.forbidden();
        return c;
    }

    boolean member(String courseId, String studentId) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id=? AND student_id=?",
                Integer.class, courseId, studentId) == 1;
    }
}
