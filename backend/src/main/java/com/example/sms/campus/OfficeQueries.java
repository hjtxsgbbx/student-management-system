package com.example.sms.campus;

import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Component;

/** Admin-only read models. Totals come from the same snapshot and scope as the page. */
@Component
final class OfficeQueries {
    private final NamedParameterJdbcTemplate sql;
    OfficeQueries(JdbcTemplate db) { this.sql = new NamedParameterJdbcTemplate(db); }

    private static final String COURSES = """
            FROM course c LEFT JOIN teacher t ON c.owner_teacher_id=t.teacher_id
            LEFT JOIN campus_offering o ON c.course_id=o.course_id
            LEFT JOIN campus_term p ON p.term_id=o.term_id
            """;
    private static final String MEMBERS = "(SELECT COUNT(*) FROM course_member m WHERE m.course_id=c.course_id)";
    private static final String DRAFTS = "(SELECT COUNT(*) FROM scoresheet sh WHERE sh.course_id=c.course_id AND sh.status='DRAFT')";
    private static final String SETUP = "(t.teacher_id IS NULL OR o.term_id IS NULL OR (p.ends_on<:today AND "+DRAFTS+">0))";
    private static final String SEATS = """
            LEAST(o.capacity,COALESCE((SELECT MIN(r.capacity) FROM campus_session se
            JOIN campus_room r ON r.room_id=se.room_id WHERE se.course_id=c.course_id),o.capacity))
            """;
    private static final String SESSIONS = """
            FROM campus_session se JOIN course c ON c.course_id=se.course_id
            JOIN campus_room r ON r.room_id=se.room_id
            LEFT JOIN campus_offering o ON o.course_id=c.course_id
            """;

    private List<Map<String,Object>> page(Map<String,Object> target, String query, String order,
            MapSqlParameterSource args, int page, int size, int total) {
        PageWindow w=PageWindow.of(page,size,total);
        target.put("total",total);
        target.put("page",w.page());
        target.put("size",size);
        args.addValue("limit",size).addValue("offset",w.offset());
        return sql.queryForList(query+" ORDER BY "+order+" LIMIT :limit OFFSET :offset",args);
    }

    void overview(Map<String,Object> result, String termId, String courseId, String category,
                  int number, int size, LocalDate date) {
        LocalDate today=Times.now().toLocalDate();
        var args=new MapSqlParameterSource("term",termId).addValue("course",courseId).addValue("today",today);
        String scope="";
        if ("unassigned".equals(termId)) scope+=" AND o.term_id IS NULL";
        else if (!termId.isBlank()) scope+=" AND o.term_id=:term";
        if (!courseId.isBlank()) scope+=" AND c.course_id=:course";
        String base=COURSES+" WHERE 1=1"+scope;
        var totals=new LinkedHashMap<>(sql.queryForMap("""
                SELECT COUNT(*) AS total,COUNT(seats) AS counted,
                  COALESCE(SUM(CASE WHEN seats IS NOT NULL THEN members ELSE 0 END),0) AS enrolled,
                  COALESCE(SUM(seats),0) AS seats,COALESCE(SUM(GREATEST(seats-members,0)),0) AS available,
                  COUNT(CASE WHEN members>=seats THEN 1 END) AS full_count,
                  COALESCE(SUM(incomplete),0) AS setup_count
                FROM (SELECT COALESCE(roster.n,0) AS members,
                  LEAST(o.capacity,COALESCE(rooms.room_limit,o.capacity)) AS seats,
                  CASE WHEN
                """+SETUP+" THEN 1 ELSE 0 END AS incomplete "+COURSES+"""
                  LEFT JOIN (SELECT course_id,COUNT(*) AS n FROM course_member GROUP BY course_id) roster
                    ON roster.course_id=c.course_id
                  LEFT JOIN (SELECT se.course_id,MIN(r.capacity) AS room_limit FROM campus_session se
                    JOIN campus_room r ON r.room_id=se.room_id GROUP BY se.course_id) rooms ON rooms.course_id=c.course_id
                  WHERE 1=1
                """+scope+") occupancy",args));
        int incomplete=((Number)totals.remove("setup_count")).intValue();
        result.put("occupancy",totals);
        var courses=page(result,"""
                SELECT c.course_id,c.name,COALESCE(o.subject_code,c.code) AS code,c.code AS section_code,
                  c.cover_key,c.owner_teacher_id,t.name AS teacher_name,
                  o.subject_code,o.credits,o.capacity,o.term_id,p.title AS term_title,p.starts_on,p.ends_on,
                  o.add_opens_on,o.add_closes_on,o.drop_closes_on,o.revision,
                """+MEMBERS+" AS members,"+DRAFTS+" AS drafts "+base,
                "p.starts_on DESC,c.created_at DESC,c.course_id",args,number,size,((Number)totals.get("total")).intValue());
        result.put("courses",courses);
        // Admission is constrained by the smallest room across all dates, not just the agenda.
        result.put("limits",courses.isEmpty()? List.of():sql.queryForList("""
                SELECT course_id,room,room_capacity,kind FROM (
                  SELECT se.course_id,r.name AS room,r.capacity AS room_capacity,se.kind,
                    ROW_NUMBER() OVER (PARTITION BY se.course_id ORDER BY r.capacity,se.session_id) AS rn
                  FROM campus_session se JOIN campus_room r ON r.room_id=se.room_id
                  WHERE se.course_id IN (:ids)
                ) ranked WHERE rn=1
                """,Map.of("ids",courses.stream().map(row->row.get("course_id")).toList())));
        args.addValue("weekEnd",today.plusDays(7)).addValue("day",date);
        String recent=SESSIONS+" WHERE se.session_date>=:today"+scope;
        result.put("days",sql.queryForList("SELECT se.session_date,COUNT(*) AS events "+recent+
                " AND se.session_date<:weekEnd GROUP BY se.session_date ORDER BY se.session_date",args));
        result.put("sessions",sql.queryForList("""
                SELECT se.session_id,se.course_id,se.session_date,se.starts_at,se.ends_at,se.kind,
                       r.name AS room,r.capacity AS room_capacity,c.name AS course_name
                """+recent+(date==null?"":" AND se.session_date=:day")+
                " ORDER BY se.session_date,se.starts_at,se.session_id LIMIT "+(date==null?4:50),args));
        alerts(result,scope,category,args,number,size,incomplete,((Number)totals.get("full_count")).intValue());
    }

    private void alerts(Map<String,Object> result, String scope, String category,
                        MapSqlParameterSource args, int number, int size, int incomplete, int full) {
        // Each row is an actionable item. An offering can have both a pending approval and no seats.
        String pending=COURSES+"""
                 JOIN scoresheet ss ON ss.course_id=c.course_id
                 JOIN result_change rc ON rc.scoresheet_id=ss.scoresheet_id
                 LEFT JOIN student s ON s.student_id=rc.student_id WHERE rc.open_slot IS NOT NULL
                """+scope;
        String missing=COURSES+"""
                 JOIN scoresheet ss ON ss.course_id=c.course_id
                 JOIN course_member cm ON cm.group_id=ss.group_id
                 JOIN student s ON s.student_id=cm.student_id
                 LEFT JOIN score g ON g.scoresheet_id=ss.scoresheet_id AND g.student_id=cm.student_id
                 WHERE ss.status='CONFIRMED' AND g.score IS NULL
                 AND NOT EXISTS (SELECT 1 FROM result_component rc WHERE rc.scoresheet_id=ss.scoresheet_id
                     AND rc.student_id=cm.student_id AND rc.exam_state IN ('ABSENT','DEFERRED'))
                """+scope;
        var counts=new LinkedHashMap<String,Integer>();
        counts.put("full",full);
        counts.put("setup",incomplete);
        counts.put("pending",sql.queryForObject("SELECT COUNT(*) "+pending,args,Integer.class));
        counts.put("missing",sql.queryForObject("SELECT COUNT(*) "+missing,args,Integer.class));
        if (!category.isBlank() && !category.equals("all") && !counts.containsKey(category))
            throw ValidationEx.field("category",category,"未知异常类型");
        int total=counts.values().stream().mapToInt(Integer::intValue).sum();
        result.put("pending",counts.get("pending"));
        result.put("alertCounts",counts);
        result.put("alertTotal",total);
        if (category.isBlank()) return;
        String identity="c.course_id,c.name AS course_name,c.code AS section_code,t.name AS teacher_name,p.title AS term_title,";
        String query="SELECT "+identity+"'full' AS kind,'名额已满' AS reason,NULL AS sno,NULL AS student_name,"
                +"NULL AS sheet,NULL AS student_id,'terms' AS target "+COURSES+" WHERE "+MEMBERS+">="+SEATS+scope
                +" UNION ALL SELECT "+identity+"""
                'setup',CASE WHEN t.teacher_id IS NULL THEN '待分配教师' WHEN o.term_id IS NULL THEN '未归入学期'
                  ELSE '学期已结束，成绩未公布' END,NULL,NULL,NULL,NULL,
                CASE WHEN o.term_id IS NULL THEN 'terms' ELSE 'handoff' END
                """+COURSES+" WHERE "+SETUP+scope
                +" UNION ALL SELECT "+identity+"""
                'pending','成绩待审批',s.sno,s.name,ss.scoresheet_id,rc.student_id,
                CASE WHEN rc.kind IN ('MAKEUP','RETAKE','DEFERRED_EXAM') THEN 'attempts' ELSE 'reviews' END
                """+pending
                +" UNION ALL SELECT "+identity+"""
                'missing','公布后缺分',s.sno,s.name,ss.scoresheet_id,s.student_id,'reviews'
                """+missing;
        String from=" FROM ("+query+") items";
        var alerts=new LinkedHashMap<String,Object>();
        String filter=category.equals("all")?"":" WHERE kind=:category";
        args.addValue("category",category);
        alerts.put("rows",page(alerts,"SELECT *"+from+filter,"kind,course_id,sheet,student_id",
                args,number,size,counts.getOrDefault(category,total)));
        result.put("alerts",alerts);
    }

    private record Creation(String requestId, String actor, String action, OffsetDateTime createdAt,
                            String applicationId, List<String> sessionIds, String sessionType) {}

    // V13 references narrow the search. The original event still determines the batch and its order.
    private static final String ID = "[0-9a-f]{32}";
    private static final Pattern CREATION = Pattern.compile("请求号=(" + ID + ") \\| 申请号=(-|" + ID
            + ") \\| 类型=(CLASS|EXAM) \\| 课次=(" + ID + "(?:," + ID + "){0,99})");

    private List<Creation> creations(String from, MapSqlParameterSource args, String query, boolean bySession) {
        if (!query.matches("[A-Za-z0-9][A-Za-z0-9_-]{0,31}"))
            throw ValidationEx.field("q",query,"请填写完整的课次号或申请号");
        if (!query.matches(ID)) return List.of();
        List<Creation> rows = new ArrayList<>();
        sql.query("SELECT h.*" + from + " ORDER BY h.created_at DESC,h.event_id DESC", args, rs -> {
            var details = CREATION.matcher(rs.getString("details"));
            if (!details.matches() || !rs.getString("event_id").equals(details.group(1))) return;
            String actor = rs.getString("actor");
            String action = rs.getString("action_name");
            String application = details.group(2).equals("-") ? null : details.group(2);
            String type = details.group(3);
            if (application == null) {
                if (!action.equals("直接排课") || !actor.matches("(ADMIN|TEACHER) · .{1,32}")) return;
            } else if (!action.equals("批准补课") || !type.equals("CLASS") || !actor.matches("ADMIN · .{1,32}")) return;
            List<String> sessions = List.of(details.group(4).split(","));
            if (new HashSet<>(sessions).size() != sessions.size()) return;
            if (bySession ? sessions.contains(query) : query.equals(application)) {
                // DATETIME stores local school time. Reading a Timestamp would shift it on UTC connections.
                rows.add(new Creation(details.group(1), actor, action, Times.of(rs.getObject("created_at", LocalDateTime.class)),
                        application, sessions, type));
            }
        });
        return rows;
    }

    Map<String,Object> history(String kind, String query, LocalDate start, LocalDate end, int number, int size) {
        boolean creation=kind.equals("creationSession") || kind.equals("creationApplication");
        if (!creation && !List.of("log","transfers","roster").contains(kind))
            throw ValidationEx.field("kind",kind,"请选择操作、排课创建、名单或转班记录");
        if (start!=null && end!=null && end.isBefore(start))
            throw ValidationEx.field("end",end,"结束日期不能早于开始日期");
        boolean log=kind.equals("log") || creation;
        boolean roster=kind.equals("roster");
        String date=log || roster?"h.created_at":"h.recorded_at";
        String from=switch (kind) {
            case "creationSession","creationApplication" ->
                    " FROM schedule_log_ref r JOIN campus_log h ON h.event_id=r.event_id" +
                    " WHERE r.ref_kind=:refKind AND r.ref_id=:q AND h.action_name IN ('直接排课','批准补课')";
            case "log" -> " FROM campus_log h WHERE 1=1";
            case "roster" -> " FROM roster_event h WHERE 1=1";
            default -> " FROM campus_transfer h LEFT JOIN student s ON s.student_id=h.student_id WHERE 1=1";
        };
        var args=new MapSqlParameterSource("q",query.strip());
        if (!creation && !query.isBlank()) from+=roster?
                " AND LOCATE(LOWER(:q),LOWER(CONCAT_WS(' ',h.actor_id,h.event_type,h.student_id,h.course_id,h.request_id)))>0":
                log?
                " AND LOCATE(LOWER(:q),LOWER(CONCAT_WS(' ',h.actor,h.action_name,h.details)))>0":
                " AND LOCATE(LOWER(:q),LOWER(CONCAT_WS(' ',s.name,s.sno,h.old_class,h.new_class,h.reason,h.actor)))>0";
        if (start!=null) {
            from+=" AND "+date+">=:start";
            args.addValue("start",start.atStartOfDay());
        }
        if (end!=null) {
            from+=" AND "+date+"<:until";
            args.addValue("until",end.plusDays(1).atStartOfDay());
        }
        if (creation) {
            PageWindow.of(number,size,0);
            boolean bySession = kind.equals("creationSession");
            args.addValue("refKind", bySession ? "S" : "A");
            return Map.of("rows",creations(from,args,query,bySession));
        }
        int count=sql.queryForObject("SELECT COUNT(*)"+from,args,Integer.class);
        var result=new LinkedHashMap<String,Object>();
        result.put("rows",page(result,(log || roster?"SELECT h.*":"SELECT h.*,s.name AS student_name,s.sno")+from,
                date+" DESC,"+(log || roster?"h.event_id":"h.transfer_id")+" DESC",args,number,size,count));
        return result;
    }
}
