package com.example.sms.schedule;

import com.example.sms.common.Times;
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
    record RoomWindow(LocalTime start, LocalTime end, List<Integer> conflictWeeks) {}
    record MinuteStart(int week, LocalTime start, LocalTime end) {}
    record Plan(int weeks, LocalDate lastDate, int enrolled, int suitableRooms, boolean roomTooSmall,
                List<Integer> conflictWeeks, int availableStarts, List<Choice> choices,
                List<Choice> sameRoom, List<Choice> spread, List<RoomWindow> roomTimeline, boolean approvalRequired,
                LocalDate today, LocalTime localTime, List<MinuteStart> minuteFallback) {}

    private SlotFinder() {}

    static Plan find(JdbcTemplate jdbc, Course course, Search search, boolean approvalRequired) {
        var slot = search.slot();
        var rooms = jdbc.query("SELECT room_id,name,capacity FROM campus_room",
                (rs, i) -> new Room(rs.getString(1), rs.getString(2), rs.getInt(3)));
        Room original = rooms.stream().filter(r -> r.roomId().equals(slot.roomId())).findFirst()
                .orElseThrow(() -> ValidationEx.field("roomId", slot.roomId(), "教室不存在"));
        rooms.removeIf(r -> r.capacity() < course.members());
        rooms.sort(Comparator.comparing((Room r) -> !r.roomId().equals(slot.roomId()))
                .thenComparingInt(Room::capacity).thenComparing(Room::name).thenComparing(Room::roomId));

        int requested = minute(slot.start());
        int duration = minute(slot.end()) - requested;
        LocalDate last = slot.date().plusWeeks(search.weeks() - 1L);
        BitSet shared = new BitSet();
        // Retain the week for the original room without disclosing the other course or its members.
        BitSet[] weekly = new BitSet[search.weeks()];
        for (int i = 0; i < weekly.length; i++) weekly[i] = new BitSet();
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
            int days = (int) (rs.getObject(1, LocalDate.class).toEpochDay() - slot.date().toEpochDay());
            if (days % 7 != 0) return;
            String roomId = rs.getString(4);
            boolean allRooms = rs.getBoolean(5);
            BitSet blocked = allRooms ? shared : occupied.computeIfAbsent(roomId, key -> new BitSet());
            // [start, start+duration) overlaps [a,b) iff start is in [a-duration+1,b) at minute precision.
            int a = minute(rs.getObject(2, LocalTime.class));
            int b = minute(rs.getObject(3, LocalTime.class));
            blocked.set(Math.max(0, a - duration + 1), b);
            if (allRooms || roomId.equals(slot.roomId())) {
                weekly[days / 7].set(Math.max(0, a - duration + 1), b);
            }
        }, course.id(), course.teacherId(), course.id(), slot.date(), last,
                search.sessionId() == null ? "" : search.sessionId(),
                time(Math.min(LAST_MINUTE, requested + duration + RADIUS)), time(Math.max(0, requested - RADIUS)));

        // Approval cannot start in the past. Keep the full room timeline for subsequent weeks.
        var now = Times.now();
        int earliest = 0;
        if (approvalRequired && !slot.date().isAfter(now.toLocalDate())) {
            earliest = slot.date().isBefore(now.toLocalDate()) ? LAST_MINUTE + 1 : minute(now.toLocalTime()) + 1;
        }
        List<Choice> choices = new ArrayList<>();
        // One best room per time. Prefer the requested time, then later before earlier for ties.
        for (int i = 0; i <= 2 * RADIUS / STEP; i++) {
            int offset = (i + 1) / 2 * STEP * (i % 2 == 0 ? -1 : 1);
            int start = requested + offset;
            if (start < earliest || start + duration > LAST_MINUTE || shared.get(start)) continue;
            for (Room room : rooms) {
                BitSet blocked = occupied.get(room.roomId());
                if (blocked != null && blocked.get(start)) continue;
                choices.add(new Choice(room.roomId(), room.name(), room.capacity(), time(start),
                        time(start + duration), offset));
                break;
            }
        }
        // The requested room sorts first at every time, so filtering cannot hide a feasible placement.
        List<Choice> sameRoom = choices.stream().filter(c -> c.roomId().equals(slot.roomId())).limit(3).toList();
        List<RoomWindow> timeline = new ArrayList<>();
        if (original.capacity() >= course.members()) {
            for (int start = requested - RADIUS; start <= requested + RADIUS; start += STEP) {
                if (start < 0 || start + duration > LAST_MINUTE) continue;
                timeline.add(new RoomWindow(time(start), time(start + duration), conflictsAt(weekly, start)));
            }
        }
        List<MinuteStart> fallback = original.capacity() < course.members() ? List.of()
                : minuteFallback(weekly, requested, duration, earliest);
        return new Plan(search.weeks(), last, course.members(), rooms.size(), original.capacity() < course.members(),
                conflictsAt(weekly, requested), choices.size(), choices.stream().limit(3).toList(),
                sameRoom, spread(choices, duration), timeline, approvalRequired, now.toLocalDate(), now.toLocalTime(),
                fallback);
    }

    // Only supplement weeks with no usable grid point. Keep both nearest starts on a tie
    // so the planner can reduce changes between weeks. No extra queries or course details.
    private static List<MinuteStart> minuteFallback(BitSet[] weekly, int requested, int duration, int earliest) {
        List<MinuteStart> result = new ArrayList<>();
        int upper = Math.min(LAST_MINUTE - duration, requested + RADIUS);
        for (int i = 0; i < weekly.length; i++) {
            int lower = Math.max(i == 0 ? earliest : 0, requested - RADIUS);
            BitSet blocked = weekly[i];
            boolean hasGridStart = false;
            for (int t = requested - RADIUS; t <= upper; t += STEP) {
                if (t >= lower && !blocked.get(t)) {
                    hasGridStart = true;
                    break;
                }
            }
            if (hasGridStart || lower > upper) continue;
            int before = blocked.previousClearBit(requested);
            int after = blocked.nextClearBit(Math.max(lower, requested));
            if (after <= upper && (before < lower || after - requested <= requested - before)) {
                result.add(new MinuteStart(i + 1, time(after), time(after + duration)));
            }
            if (before >= lower && (after > upper || requested - before <= after - requested)) {
                result.add(new MinuteStart(i + 1, time(before), time(before + duration)));
            }
        }
        return result;
    }

    private static List<Integer> conflictsAt(BitSet[] weekly, int minute) {
        List<Integer> weeks = new ArrayList<>();
        for (int i = 0; i < weekly.length; i++) {
            if (weekly[i].get(minute)) weeks.add(i + 1);
        }
        return weeks;
    }

    /** Anchor the nearest feasible time. Maximize the union of three equal-length intervals,
     * then minimize total displacement. The input order breaks exact ties deterministically. */
    static List<Choice> spread(List<Choice> ordered, int duration) {
        if (ordered.size() <= 3) return List.copyOf(ordered);
        int first = ordered.get(0).shiftMinutes();
        int bestCoverage = -1;
        int bestShift = Integer.MAX_VALUE;
        int second = 1, third = 2;
        // At most C(24,2) = 276 pairs. Each additional interval adds at most one duration.
        for (int i = 1; i < ordered.size() - 1; i++) {
            int a = ordered.get(i).shiftMinutes();
            for (int k = i + 1; k < ordered.size(); k++) {
                int b = ordered.get(k).shiftMinutes();
                int lo = Math.min(first, Math.min(a, b));
                int hi = Math.max(first, Math.max(a, b));
                int mid = first + a + b - lo - hi;
                int coverage = duration + Math.min(duration, mid - lo) + Math.min(duration, hi - mid);
                int shift = Math.abs(a) + Math.abs(b);
                if (coverage > bestCoverage || (coverage == bestCoverage && shift < bestShift)) {
                    bestCoverage = coverage;
                    bestShift = shift;
                    second = i;
                    third = k;
                }
            }
        }
        return List.of(ordered.get(0), ordered.get(second), ordered.get(third));
    }

    private static int minute(LocalTime t) {
        return t.toSecondOfDay() / 60;
    }

    private static LocalTime time(int minute) {
        return LocalTime.ofSecondOfDay(minute * 60L);
    }
}
