package com.example.sms.schedule;

import static com.example.sms.schedule.EnrollmentGuard.conflict;
import static com.example.sms.schedule.ScheduleStore.id;
import static com.example.sms.schedule.ScheduleStore.text;

import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CampusInbox;
import com.example.sms.common.ApiException;
import com.example.sms.common.RequestIdFilter;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.schedule.ScheduleStore.Course;
import com.example.sms.schedule.ScheduleStore.Room;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Service
class TimetableService {
    private final JdbcTemplate jdbc;
    private final EnrollmentGuard guard;
    private final ScheduleStore store;
    private final CampusInbox inbox;

    private final com.example.sms.common.LiveUpdates live;

    TimetableService(JdbcTemplate jdbc, EnrollmentGuard guard, ScheduleStore store, CampusInbox inbox,
                     com.example.sms.common.LiveUpdates live) {
        this.live=live;
        this.jdbc = jdbc;
        this.guard = guard;
        this.store = store;
        this.inbox = inbox;
    }

    record RoomInput(String name, Integer capacity) {}
    record Slot(String courseId, String roomId, LocalDate date, LocalTime start, LocalTime end) {
        void requireWithinTerm(Course course, String label) {
            if (date.isBefore(course.starts()) || date.isAfter(course.ends())) {
                throw ValidationEx.field("date", date, label + "超出开课学期 " + course.starts() + " 至 " + course.ends());
            }
        }
    }
    record Handoff(String courseId, Integer revision) {}
    record Batch(String kind, List<Slot> rows, boolean preview, Handoff handoff) {
        Batch(String kind, List<Slot> rows, boolean preview) {
            this(kind, rows, preview, null);
        }
    }
    record Move(Slot slot, int version) {}
    record Search(Slot slot, Integer weeks, String sessionId, int version, String kind) {}
    private record Existing(String courseId, String kind, int version, boolean frozen, Slot slot) {}
    record Clash(int row, String proposed, String other, List<String> reasons) {}
    record Outcome(List<Clash> conflicts, List<String> saved, List<Integer> approvalRows) {}
    private record Candidate(Slot slot, Course course, String label) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Room room(RoomInput request) {
        ScheduleStore.staff();
        String name = text(request.name, "name", 100);
        if (request.capacity == null || request.capacity < 1 || request.capacity > 100000) {
            throw ValidationEx.field("capacity", request.capacity, "教室座位数应为 1 至 100000");
        }
        guard.lock();
        if (jdbc.queryForObject("SELECT COUNT(*) FROM campus_room WHERE name=?", Integer.class, name) > 0) {
            throw conflict("DUPLICATE_ROOM", "该教室已登记");
        }
        Room room = new Room(id(), name, request.capacity);
        jdbc.update("INSERT INTO campus_room(room_id,name,capacity) VALUES(?,?,?)", room.roomId(), name, room.capacity());
        return room;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Outcome create(Batch batch) {
        return createBatch(batch, null);
    }

    // Only an approved request can supply this link. Never take it from a direct scheduling payload.
    @Transactional(propagation = Propagation.MANDATORY)
    public void scheduleApprovedExtra(String applicationId, List<Slot> slots) {
        if (!ScheduleStore.admin(ScheduleStore.staff()) || applicationId == null || applicationId.isBlank()) {
            throw new IllegalStateException("Expected an authorized approval");
        }
        createBatch(new Batch("CLASS", slots, false), applicationId);
    }

    private Outcome createBatch(Batch batch, String applicationId) {
        CurrentUser user = ScheduleStore.staff();
        guard.lock();
        if (!"CLASS".equals(batch.kind) && !"EXAM".equals(batch.kind)) {
            throw ValidationEx.field("kind", batch.kind, "请选择上课或考试");
        }
        if (batch.rows == null || batch.rows.isEmpty() || batch.rows.size() > 100) {
            throw ValidationEx.field("rows", null, "每次请安排 1 至 100 个场次");
        }
        List<Clash> conflicts = new ArrayList<>();
        List<Candidate> previous = new ArrayList<>();
        // Cache only within this locked request. A later submission must read the policy again.
        Map<String, Boolean> approvalByCourse = new HashMap<>();
        List<Integer> approvalRows = new ArrayList<>();
        for (Slot slot : batch.rows) {
            int row = previous.size() + 1;
            Candidate candidate = inspect(slot, row, "", user, conflicts);
            if (approvalByCourse.computeIfAbsent(candidate.course.id(), id -> requiresApproval(user, batch.kind, id))) {
                approvalRows.add(row);
            }
            for (Candidate other : previous) {
                if (overlaps(slot, other.slot)) {
                    compare(row, candidate, other.course.id(), other.course.teacherId(), other.slot.roomId,
                            other.label, conflicts);
                }
            }
            previous.add(candidate);
        }
        if (batch.handoff != null) checkHandoff(batch);
        if (batch.preview) return new Outcome(conflicts, List.of(), approvalRows);
        rejectConflicts(conflicts);
        if (!approvalRows.isEmpty()) {
            throw conflict("APPROVAL_REQUIRED", "本学期请通过教务申请办理补课或由教务统一排课");
        }
        List<String> saved = new ArrayList<>();
        for (Slot slot : batch.rows) {
            String sessionId = id();
            jdbc.update("""
                    INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                    VALUES(?,?,?,?,?,?,?)
                    """, sessionId, slot.courseId, slot.roomId, batch.kind, slot.date, slot.start, slot.end);
            saved.add(sessionId);
        }
        recordCreation(user, applicationId, batch.kind, saved);
        batch.rows.stream().map(Slot::courseId).distinct().sorted().forEach(this::changed);
        return new Outcome(List.of(), saved, List.of());
    }

    private void recordCreation(CurrentUser actor, String applicationId, String kind, List<String> saved) {
        String requestId = RequestIdFilter.currentId();
        if (requestId == null) {
            throw new IllegalStateException("Missing request ID for schedule audit");
        }
        String details = "请求号=" + requestId + " | 申请号=" + (applicationId == null ? "-" : applicationId)
                + " | 类型=" + kind + " | 课次=" + String.join(",", saved);
        jdbc.update("INSERT INTO campus_log(event_id,actor,action_name,details,created_at) VALUES (?,?,?,?,?)",
                requestId, actor.role() + " · " + actor.userId(),
                applicationId == null ? "直接排课" : "批准补课", details, Times.now());
        // Keep references with the audit event, even if a lesson is subsequently cancelled.
        List<Object[]> refs = new ArrayList<>(saved.size() + 1);
        for (String id : saved) refs.add(new Object[]{requestId, "S", id});
        if (applicationId != null) refs.add(new Object[]{requestId, "A", applicationId});
        jdbc.batchUpdate("INSERT INTO schedule_log_ref(event_id,ref_kind,ref_id) VALUES (?,?,?)", refs);
    }

    // The handoff is a draft. Recheck its course under the same lock as the ordinary batch.
    private void checkHandoff(Batch batch) {
        Handoff origin = batch.handoff;
        if (!"CLASS".equals(batch.kind) || origin.revision == null || batch.rows.size() < 2 || batch.rows.size() > 52) {
            throw ValidationEx.field("handoff", null, "请使用 2 至 52 周的上课清单");
        }
        Slot first = batch.rows.get(0);
        int duration = first.end.toSecondOfDay() - first.start.toSecondOfDay();
        for (int i = 0; i < batch.rows.size(); i++) {
            Slot row = batch.rows.get(i);
            if (!row.courseId.equals(origin.courseId)
                    || row.date.toEpochDay() - first.date.toEpochDay() != 7L * i
                    || row.end.toSecondOfDay() - row.start.toSecondOfDay() != duration) {
                throw ValidationEx.field("handoff", null, "清单须为同一教学班连续各周的等时长安排");
            }
        }
        Integer revision = jdbc.queryForObject("SELECT revision FROM campus_offering WHERE course_id=?",
                Integer.class, origin.courseId);
        if (!origin.revision.equals(revision)) {
            throw conflict("HANDOFF_STALE", "教学班已变更，请刷新课表后重新生成教务清单");
        }
    }

    private boolean requiresApproval(CurrentUser user, String kind, String courseId) {
        return user.isTeacher() && "CLASS".equals(kind) && AcademicRules.approvalRequired(jdbc, courseId);
    }

    void changed(String courseId) {
        live.timetable(courseId);
    }

    // Suggestions are a snapshot. Only create/move take the write lock and commit.
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public SlotFinder.Plan suggest(Search search) {
        CurrentUser user = ScheduleStore.staff();
        if (search.weeks == null || search.weeks < 1 || search.weeks > 52
                || (search.sessionId != null && search.weeks != 1)) {
            throw ValidationEx.field("weeks", search.weeks, "请选择 1 至 52 周，调课只能调整本次");
        }
        String kind = search.kind == null ? "CLASS" : search.kind;
        if (!"CLASS".equals(kind) && !"EXAM".equals(kind)) {
            throw ValidationEx.field("kind", kind, "请选择上课或考试");
        }
        if (search.sessionId != null) {
            kind = checkMove(search.sessionId, new Move(search.slot, search.version)).kind();
        }
        Course course = validateSlot(search.slot, 1);
        if (course.ends().toEpochDay() - search.slot.date.toEpochDay() < (search.weeks - 1) * 7L) {
            throw ValidationEx.field("weeks", search.weeks, "最后一次安排超出开课学期");
        }
        return SlotFinder.find(jdbc, course, search, requiresApproval(user, kind, course.id()));
    }

    private Existing checkMove(String sessionId, Move request) {
        var session = jdbc.query("""
                SELECT course_id,kind,version,roll_taken,
                    (SELECT COUNT(*) FROM campus_attendance a WHERE a.session_id=s.session_id),
                    room_id,session_date,starts_at,ends_at
                FROM campus_session s WHERE session_id=?
                """, (rs, i) -> new Existing(rs.getString(1), rs.getString(2), rs.getInt(3),
                        rs.getBoolean(4) || rs.getInt(5) > 0,
                        new Slot(rs.getString(1),rs.getString(6),rs.getObject(7,LocalDate.class),
                                rs.getObject(8,LocalTime.class),rs.getObject(9,LocalTime.class))), sessionId).stream().findFirst()
                .orElseThrow(() -> ApiException.of(HttpStatus.NOT_FOUND, "NO_SESSION", "安排已不存在"));
        store.managed(session.courseId());
        Slot slot = request.slot;
        if (slot == null || !session.courseId().equals(slot.courseId)) {
            throw ValidationEx.field("courseId", null, "调课不能更换教学班");
        }
        if (session.version() != request.version) throw conflict("STALE_SESSION", "安排已更新，请刷新后再调整");
        if (session.frozen()) throw conflict("ATTENDANCE_EXISTS", "本课次已有考勤或请假记录，不能调整");
        if ("EXAM".equals(session.kind()) && jdbc.queryForObject(
                "SELECT COUNT(*) FROM academic_request WHERE session_id=? AND kind='DEFER' AND open_key IS NOT NULL",
                Integer.class,sessionId)>0) throw conflict("DEFER_PENDING","该考试有缓考正在审批，请先处理申请");
        return session;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Outcome move(String sessionId, Move request) {
        CurrentUser user = ScheduleStore.staff();
        guard.lock();
        Existing session = checkMove(sessionId, request);
        Slot slot = request.slot;
        if (requiresApproval(user, session.kind(), session.courseId()))
            throw conflict("APPROVAL_REQUIRED","本学期请通过教务申请办理调课");
        List<Clash> conflicts = new ArrayList<>();
        inspect(slot, 1, sessionId, user, conflicts);
        rejectConflicts(conflicts);
        if (session.slot().equals(slot)) return new Outcome(List.of(), List.of(sessionId), List.of());
        jdbc.update("""
                UPDATE campus_session SET room_id=?,session_date=?,starts_at=?,ends_at=?,version=version+1
                WHERE session_id=?
                """, slot.roomId, slot.date, slot.start, slot.end, sessionId);
        if ("EXAM".equals(session.kind())) {
            jdbc.update("DELETE FROM campus_notice WHERE recipient_role='STUDENT' AND event_key=?", "due-exam-"+sessionId);
        }
        // Moving a cohort to a larger room can release seats just like a withdrawal.
        guard.afterRemoval(slot.courseId);
        String tab = "CLASS".equals(session.kind()) ? "timetable" : "exams";
        String note = "CLASS".equals(session.kind()) ? "上课安排已调整，请核对课表" : "考试安排已调整，请核对考场和时间";
        for (String student : jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id=?",
                String.class, slot.courseId)) {
            inbox.notify("STUDENT", student, note, tab, "move-" + sessionId + "-" + session.version() + "-" + student);
        }
        changed(slot.courseId);
        return new Outcome(List.of(), List.of(sessionId), List.of());
    }

    private Course validateSlot(Slot slot, int row) {
        if (slot == null || slot.date == null || slot.start == null || slot.end == null
                || !slot.start.isBefore(slot.end) || slot.start.getSecond() != 0 || slot.end.getSecond() != 0
                || slot.start.getNano() != 0 || slot.end.getNano() != 0) {
            throw ValidationEx.field("rows", row, "第 " + row + " 行请提供有效日期和起止时间，精确到分钟");
        }
        Course course = store.managed(slot.courseId);
        slot.requireWithinTerm(course, "第 " + row + " 行");
        return course;
    }

    private Candidate inspect(Slot slot, int row, String exclude, CurrentUser user, List<Clash> conflicts) {
        Course course = validateSlot(slot, row);
        Room room = jdbc.query("SELECT room_id,name,capacity FROM campus_room WHERE room_id=?",
                (rs, i) -> new Room(rs.getString(1), rs.getString(2), rs.getInt(3)), slot.roomId)
                .stream().filter(r -> r.roomId().equals(slot.roomId)).findFirst()
                .orElseThrow(() -> ValidationEx.field("roomId", slot.roomId, "第 " + row + " 行教室不存在"));
        String label = "第 " + row + " 行 " + course.code() + " " + slot.date + " " + slot.start + "–" + slot.end
                + " " + room.name();
        Candidate candidate = new Candidate(slot, course, label);
        if (course.members() > room.capacity()) {
            conflicts.add(new Clash(row, label, room.name(), List.of("教室容量不足，现有 " + course.members()
                    + " 人，只有 " + room.capacity() + " 个座位")));
        }
        jdbc.query("""
                SELECT s.course_id,COALESCE(o.subject_code,c.code),c.owner_teacher_id,s.room_id,r.name,s.starts_at,s.ends_at,s.kind,s.session_id
                FROM campus_session s JOIN course c ON c.course_id=s.course_id
                LEFT JOIN campus_offering o ON o.course_id=c.course_id
                JOIN campus_room r ON r.room_id=s.room_id
                WHERE s.session_date=? AND s.starts_at<? AND s.ends_at>? AND s.session_id<>?
                ORDER BY s.starts_at,s.session_id
                """, rs -> {
            String teacher = rs.getString(3);
            String title = ScheduleStore.admin(user) || teacher.equals(user.userId())
                    ? rs.getString(2) + " " + rs.getString(5)
                    : "其他教学班 · 场次 " + rs.getString(9).substring(0, Math.min(8, rs.getString(9).length()));
            String other = title + ("CLASS".equals(rs.getString(8)) ? " 上课 " : " 考试 ") + slot.date
                    + " " + rs.getObject(6, LocalTime.class) + "–" + rs.getObject(7, LocalTime.class);
            compare(row, candidate, rs.getString(1), teacher, rs.getString(4), other, conflicts);
        }, slot.date, slot.end, slot.start, exclude);
        return candidate;
    }

    private boolean overlaps(Slot a, Slot b) {
        return a.date.equals(b.date) && a.start.isBefore(b.end) && a.end.isAfter(b.start);
    }

    private void compare(int row, Candidate proposed, String courseId, String teacherId,
                         String roomId, String other, List<Clash> conflicts) {
        List<String> reasons = new ArrayList<>();
        if (proposed.course.teacherId().equals(teacherId)) reasons.add("教师时间冲突");
        if (proposed.slot.roomId.equals(roomId)) reasons.add("同一教室重复安排");
        if (proposed.course.id().equals(courseId)) {
            reasons.add("同一教学班重复安排");
        } else {
            int shared = jdbc.queryForObject("""
                    SELECT COUNT(*) FROM course_member a JOIN course_member b ON a.student_id=b.student_id
                    WHERE a.course_id=? AND b.course_id=?
                    """, Integer.class, proposed.course.id(), courseId);
            if (shared > 0) reasons.add(shared + " 名学生时间冲突");
        }
        if (!reasons.isEmpty()) conflicts.add(new Clash(row, proposed.label, other, reasons));
    }

    void rejectConflicts(List<Clash> conflicts) {
        if (!conflicts.isEmpty()) {
            Clash first = conflicts.get(0);
            throw ApiException.withDetails(HttpStatus.CONFLICT, "SCHEDULE_CONFLICT",
                    first.proposed + " 与 " + first.other + " " + String.join("、", first.reasons),
                    Map.of("conflicts", conflicts));
        }
    }
}
