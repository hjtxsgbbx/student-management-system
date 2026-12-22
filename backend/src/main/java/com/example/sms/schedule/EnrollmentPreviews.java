package com.example.sms.schedule;

import com.example.sms.schedule.ScheduleStore.Opening;
import com.example.sms.schedule.ScheduleStore.SwitchSource;
import java.math.BigDecimal;
import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

/** Student-only projections in the catalog's read transaction. No ticket or seat is reserved. */
@Repository
class EnrollmentPreviews {
    private final NamedParameterJdbcTemplate jdbc;
    private final AcademicRules rules;

    EnrollmentPreviews(NamedParameterJdbcTemplate jdbc, AcademicRules rules) {
        this.jdbc = jdbc;
        this.rules = rules;
    }

    record Overlap(int week, LocalDate date, LocalTime start, LocalTime end, String kind,
                   String otherKind, String otherCode, String otherName) {}
    record Preview(List<Overlap> conflicts, Integer estimatedPosition, int affectedLeaves, String blockedReason) {}
    private record Departure(String blockReason, int leaves) {}

    Map<String, Preview> forPage(String student, List<Opening> courses,
                                 Map<String, SwitchSource> sources, LocalDate today) {
        var targets = courses.stream().filter(c -> !c.joined() && !today.isAfter(c.endsOn())).toList();
        if (targets.isEmpty()) return Map.of();
        var blocks = admissionBlocks(student, targets);
        var departures = departures(student, sources);
        var overlaps = overlaps(student, targets, sources);
        var balances = new HashMap<String, AcademicRules.Credits>();
        var terms = targets.stream().map(Opening::termId).distinct().toList();
        for (var credit : rules.creditsForTerms(student, terms)) balances.put(credit.termId(), credit);
        var result = new HashMap<String, Preview>();
        for (Opening c : targets) {
            SwitchSource source = sources.get(c.courseId());
            var departure = source == null ? null : departures.get(source.courseId());
            var conflicts = overlaps.getOrDefault(c.courseId(), List.of());
            String reason = blocks.get(c.courseId());
            if (departure != null && departure.blockReason() != null) {
                reason = departure.blockReason();
            } else if (reason == null) {
                // switchSources only pairs sections with equal credits in the same term.
                reason = balances.get(c.termId()).blockReason(source == null ? c.credits() : BigDecimal.ZERO);
            }
            int limit = c.roomLimit() == null ? c.capacity() : Math.min(c.capacity(), c.roomLimit());
            boolean open = !today.isAfter(c.addClosesOn()) && (c.addOpensOn() == null || !today.isBefore(c.addOpensOn()));
            // This is the entry position, before any immediate promotions. A switch never joins the queue.
            boolean timeAllowed = conflicts.isEmpty() || (c.conflictAllowed() && c.conflictApproved());
            Integer position = open && source == null && c.position() == null && reason == null && timeAllowed
                    && (c.enrolled() >= limit || c.waiting() > 0) ? c.waiting() + 1 : null;
            result.put(c.courseId(), new Preview(conflicts, position, departure == null ? 0 : departure.leaves(), reason));
        }
        return result;
    }

    private Map<String, List<Overlap>> overlaps(String student, List<Opening> targets, Map<String, SwitchSource> sources) {
        // Match the Monday-to-Sunday weeks used by the timetable, including the partial first week.
        var mondays = new HashMap<String, LocalDate>();
        for (Opening c : targets) {
            if (c.sessionCount() > 0) mondays.put(c.courseId(), c.startsOn().with(DayOfWeek.MONDAY));
        }
        if (mondays.isEmpty()) return Map.of();
        var result = new HashMap<String, List<Overlap>>();
        jdbc.query("""
                SELECT a.course_id,a.session_date,GREATEST(a.starts_at,b.starts_at),LEAST(a.ends_at,b.ends_at),
                       a.kind,b.kind,o.subject_code,c.name,b.course_id
                """ + EnrollmentGuard.STUDENT_OVERLAPS + """
                JOIN campus_offering o ON o.course_id=b.course_id
                JOIN course c ON c.course_id=b.course_id
                WHERE a.course_id IN (:targets) AND m.student_id=:student
                ORDER BY a.course_id,a.session_date,a.starts_at,b.starts_at,b.session_id
                """, Map.of("targets", mondays.keySet(), "student", student), rs -> {
            String id = rs.getString(1);
            SwitchSource source = sources.get(id);
            // On a successful switch only the source disappears from this student's timetable.
            if (source != null && source.courseId().equals(rs.getString(9))) return;
            LocalDate date = rs.getObject(2, LocalDate.class);
            int week = 1 + (int) ChronoUnit.WEEKS.between(mondays.get(id), date);
            result.computeIfAbsent(id, ignored -> new ArrayList<>()).add(new Overlap(week, date,
                    rs.getTime(3).toLocalTime(), rs.getTime(4).toLocalTime(), rs.getString(5),
                    rs.getString(6), rs.getString(7), rs.getString(8)));
        });
        return result;
    }

    private Map<String, String> admissionBlocks(String student, List<Opening> targets) {
        var result = new HashMap<String, String>();
        jdbc.query("""
                SELECT d.course_id,CASE
                  WHEN a.class_id IS NULL THEN '请先联系教务确认所在班级'
                  WHEN sh.status='CONFIRMED' THEN '该班成绩单已确认，不能再自行加入'
                  WHEN EXISTS (
                    SELECT 1 FROM campus_offering o JOIN course_member m ON m.course_id=o.course_id
                    WHERE m.student_id=:student AND o.term_id=d.term_id AND UPPER(o.subject_code)=UPPER(d.subject_code)
                      AND o.credits<>d.credits
                  ) THEN '已选同科目教学班，学分不一致，不能换班'
                END
                FROM campus_offering d
                LEFT JOIN student s ON s.student_id=:student
                LEFT JOIN school_class a ON a.class_id=s.class_id
                LEFT JOIN course_group g ON g.class_id=s.class_id AND g.course_id=d.course_id
                LEFT JOIN scoresheet sh ON sh.group_id=g.group_id
                WHERE d.course_id IN (:targets)
                """, Map.of("targets", targets.stream().map(Opening::courseId).toList(), "student", student), rs -> {
            if (rs.getString(2) != null) result.put(rs.getString(1), rs.getString(2));
        });
        return result;
    }

    private Map<String, Departure> departures(String student, Map<String, SwitchSource> sources) {
        if (sources.isEmpty()) return Map.of();
        var ids = sources.values().stream().map(SwitchSource::courseId).distinct().toList();
        var result = new HashMap<String, Departure>();
        // Match departure and leave archiving without exposing scores or application details.
        jdbc.query("""
                SELECT m.course_id, CASE WHEN sh.status='CONFIRMED' OR s.score IS NOT NULL
                        OR rc.practice_score IS NOT NULL OR rc.routine_score IS NOT NULL OR rc.exam_score IS NOT NULL
                        OR rc.exam_state IN ('ABSENT','DEFERRED')
                       THEN '原班已有成绩、考核记录或成绩单已确认，暂不能换班'
                       WHEN EXISTS (SELECT 1 FROM academic_request r WHERE r.course_id=m.course_id
                            AND r.actor_id=m.student_id AND r.kind='DEFER' AND r.open_key IS NOT NULL)
                       THEN '原班缓考审批中，请先撤回申请或等待审批结果' END,
                       (SELECT COUNT(*) FROM campus_session cs JOIN campus_attendance a ON a.session_id=cs.session_id
                        WHERE cs.course_id=m.course_id AND cs.roll_taken=0 AND a.student_id=m.student_id
                          AND a.leave_status IS NOT NULL)
                FROM course_member m
                LEFT JOIN scoresheet sh ON sh.group_id=m.group_id
                LEFT JOIN score s ON s.scoresheet_id=sh.scoresheet_id AND s.student_id=m.student_id
                LEFT JOIN result_component rc ON rc.scoresheet_id=sh.scoresheet_id AND rc.student_id=m.student_id
                WHERE m.student_id=:student AND m.course_id IN (:sources)
                """, Map.of("sources", ids, "student", student), rs -> {
            result.put(rs.getString(1), new Departure(rs.getString(2), rs.getInt(3)));
        });
        return result;
    }
}
