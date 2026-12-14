package com.example.sms.schedule;

import com.example.sms.common.ValidationEx;
import com.example.sms.schedule.ScheduleStore.Course;
import com.example.sms.schedule.ScheduleStore.Room;
import com.example.sms.schedule.TimetableService.Search;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.BitSet;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;

/** Find one room and one start time that work across every requested week. */
final class SlotFinder {
    private static final int RADIUS = 180;
    private static final int STEP = 15;
    private static final int LAST_MINUTE = 24 * 60 - 1;

    record Choice(String roomId, String roomName, int capacity, LocalTime start, LocalTime end,
                  int shiftMinutes) {}
    record Plan(int weeks, LocalDate lastDate, int enrolled, int suitableRooms, List<Choice> choices) {}

    private SlotFinder() {}

    static Plan find(JdbcTemplate jdbc, Course course, Search search) {
        var slot = search.slot();
        var rooms = jdbc.query("SELECT room_id,name,capacity FROM campus_room",
                (rs, i) -> new Room(rs.getString(1), rs.getString(2), rs.getInt(3)));
        if (rooms.stream().noneMatch(r -> r.roomId().equals(slot.roomId()))) {
            throw ValidationEx.field("roomId", slot.roomId(), "教室不存在");
        }
        rooms.removeIf(r -> r.capacity() < course.members());
        rooms.sort(Comparator.comparing((Room r) -> !r.roomId().equals(slot.roomId()))
                .thenComparingInt(Room::capacity).thenComparing(Room::name).thenComparing(Room::roomId));

        int requested = minute(slot.start());
        int duration = minute(slot.end()) - requested;
        LocalDate last = slot.date().plusWeeks(search.weeks() - 1L);
        BitSet shared = new BitSet();
        Map<String, BitSet> occupied = new HashMap<>();
        // The intersection of free slots across weeks is the complement of their union of conflicts.
        jdbc.query("""
                SELECT s.session_date,s.starts_at,s.ends_at,s.room_id,
                       CASE WHEN s.course_id=? OR c.owner_teacher_id=? OR EXISTS (
                           SELECT 1 FROM course_member a JOIN course_member b ON a.student_id=b.student_id
                           WHERE a.course_id=? AND b.course_id=s.course_id
                       ) THEN 1 ELSE 0 END
                FROM campus_session s JOIN course c ON c.course_id=s.course_id
                WHERE s.session_date BETWEEN ? AND ? AND s.session_id<>?
                  AND s.starts_at<? AND s.ends_at>?
                """, rs -> {
            if ((rs.getObject(1, LocalDate.class).toEpochDay() - slot.date().toEpochDay()) % 7 != 0) return;
            BitSet blocked = rs.getBoolean(5) ? shared
                    : occupied.computeIfAbsent(rs.getString(4), key -> new BitSet());
            // [start, start+duration) overlaps [a,b) iff start is in [a-duration+1,b) at minute precision.
            int a = minute(rs.getObject(2, LocalTime.class));
            int b = minute(rs.getObject(3, LocalTime.class));
            blocked.set(Math.max(0, a - duration + 1), b);
        }, course.id(), course.teacherId(), course.id(), slot.date(), last,
                search.sessionId() == null ? "" : search.sessionId(),
                time(Math.min(LAST_MINUTE, requested + duration + RADIUS)), time(Math.max(0, requested - RADIUS)));

        List<Choice> choices = new ArrayList<>();
        // One best room per time. Prefer the requested time, then later before earlier for ties.
        for (int i = 0; i <= 2 * RADIUS / STEP && choices.size() < 3; i++) {
            int offset = (i + 1) / 2 * STEP * (i % 2 == 0 ? -1 : 1);
            int start = requested + offset;
            if (start < 0 || start + duration > LAST_MINUTE || shared.get(start)) continue;
            for (Room room : rooms) {
                BitSet blocked = occupied.get(room.roomId());
                if (blocked != null && blocked.get(start)) continue;
                choices.add(new Choice(room.roomId(), room.name(), room.capacity(), time(start),
                        time(start + duration), offset));
                break;
            }
        }
        return new Plan(search.weeks(), last, course.members(), rooms.size(), List.copyOf(choices));
    }

    private static int minute(LocalTime t) {
        return t.toSecondOfDay() / 60;
    }

    private static LocalTime time(int minute) {
        return LocalTime.ofSecondOfDay(minute * 60L);
    }
}
