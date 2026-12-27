package com.example.sms.schedule;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.PageWindow;
import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseName;
import com.example.sms.schedule.ScheduleProposals.Proposal;
import com.example.sms.schedule.ScheduleProposals.RetrySource;
import com.example.sms.schedule.TimetableService.Slot;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.JdbcUtils;
import org.springframework.stereotype.Service;

import static com.example.sms.schedule.ScheduleProposals.MAX_WEEKS;
import static com.example.sms.schedule.ScheduleProposals.changed;
import static com.example.sms.schedule.ScheduleProposals.extraKey;

/** Read-only projection for the inbox and the full, versioned approval search. */
@Service
class ApprovalArchive {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ScheduleProposals proposals;
    private final boolean mysql;

    ApprovalArchive(JdbcTemplate db, ObjectMapper json, ScheduleProposals proposals,
                    @Value("${spring.datasource.driver-class-name}") String driver) {
        this.db=db;
        this.json=json;
        this.proposals=proposals;
        this.mysql="com.mysql.cj.jdbc.Driver".equals(driver);
    }

    private record StoredProposal(String course,String data) {}

    void addWeeklyDetails(List<Map<String,Object>> rows,CurrentUser viewer) {
        addWeeklyDetails(rows,viewer,false);
    }

    private void addWeeklyDetails(List<Map<String,Object>> rows,CurrentUser viewer,boolean searchOnly) {
        var byRequest=new HashMap<String,Proposal>();
        // Reuse only the parsed value within this batch. Each approval still needs its own
        // identity, parent, revision and public fields checked below.
        var parsed=new HashMap<StoredProposal,Proposal>();
        var sourceIds=new HashSet<String>();
        for (var row:rows) {
            String stored=(String)row.remove("proposed_slot");
            Object assignedSession=row.remove("source_session");
            if (!"EXTRA".equals(row.get("kind"))) continue;
            if (assignedSession!=null) {
                row.put("summary",row.get("summary")+" · 申请数据异常，无法批准");
                continue;
            }
            // No JSON object can be complete without a closing brace. The normal
            // inbox still reports the diagnostic, while search omits invalid rows.
            if (searchOnly && (stored==null || stored.indexOf('}')<0)) continue;
            try {
                var key=new StoredProposal((String)row.get("course_id"),stored);
                var proposal=parsed.computeIfAbsent(key,k->proposals.readProposal(k.course,k.data,true));
                if (proposal.retryOf()!=null) {
                    if (!proposal.retryOf().matches("[0-9a-f]{32}")) throw changed();
                    sourceIds.add(proposal.retryOf());
                }
                byRequest.put((String)row.get("request_id"),proposal);
            } catch (ApiException invalid) {
                row.put("summary",row.get("summary")+" · 申请数据异常，无法批准");
            }
        }
        // A streaming Connector/J result cannot run a second query on the same connection.
        var sources=searchOnly && mysql?joinedSources(rows):proposals.retrySources(sourceIds);
        var rooms=new HashMap<String,String>();
        for (var row:rows) {
            String openKey=(String)row.remove("open_key");
            Object revision=row.remove("session_version");
            Object courseName=row.remove("course_name");
            Object subjectCode=row.remove("subject_code");
            Object sectionCode=row.remove("section_code");
            String submittedName=(String)row.remove("submitted_name");
            String submittedCode=(String)row.remove("submitted_code");
            var proposal=byRequest.get(row.get("request_id"));
            if (proposal==null) continue;
            var slots=proposal.slots();
            try {
                String course=(String)row.get("course_id");
                if (openKey!=null && !openKey.equals(extraKey((String)row.get("actor_id"),slots))) throw changed();
                if (proposal.retryOf()!=null) {
                    String actor=(String)row.get("actor_id");
                    if (!"TEACHER".equals(row.get("actor_role")) || !actor.equals(row.get("teacher_id"))
                            || !(ScheduleStore.admin(viewer) || viewer.isTeacher() && actor.equals(viewer.userId()))
                            || proposal.retryOf().equals(row.get("request_id"))) throw changed();
                    proposals.verifySource(sources.get(proposal.retryOf()),actor,(String)row.get("term_id"),course,(Integer)revision,slots);
                    row.put("retryOf",proposal.retryOf());
                }
            } catch (ApiException invalid) {
                row.put("summary",row.get("summary")+" · 申请数据异常，无法批准");
                continue;
            }
            // Use the approved proposal even after lessons move or pass. Room names in the summary may contain dates.
            if (ScheduleStore.admin(viewer) && "APPROVED".equals(row.get("status")) && openKey==null
                    && "TEACHER".equals(row.get("actor_role")) && row.get("actor_id").equals(row.get("teacher_id"))) {
                row.put("approvedDates",slots.size()==1 ? List.of(slots.get(0).date().toString())
                        : slots.stream().map(s->s.date().toString()).toList());
                if (courseName!=null) row.put("courseName",courseName);
                if (subjectCode!=null) row.put("subjectCode",subjectCode);
                if (sectionCode!=null) row.put("sectionCode",sectionCode);
                if (submittedName==null && submittedCode==null) {
                    addLegacyCourse(row,slots.get(0));
                } else if (submittedName!=null && !submittedName.isBlank() && !CourseName.tooLong(submittedName)
                        && submittedCode!=null && !submittedCode.isBlank()) {
                    row.put("submittedCourseName",submittedName);
                    row.put("submittedSubjectCode",submittedCode);
                }
            }
            if (searchOnly || slots.size()==1) continue;
            String room=rooms.computeIfAbsent(slots.get(0).roomId(),id->db.queryForList(
                    "SELECT name FROM campus_room WHERE room_id=?",String.class,id).stream().findFirst().orElse("教室已移除"));
            row.put("weeklySlots",slots.stream().map(s->Map.of("date",s.date().toString(),"start",s.start().toString(),
                    "end",s.end().toString(),"roomId",s.roomId(),"roomName",room)).toList());
            // Preserve the offering version the applicant saw, even if the offering has since changed.
            if (viewer.isTeacher() && viewer.userId().equals(row.get("actor_id")) && "TEACHER".equals(row.get("actor_role"))
                    && "REJECTED".equals(row.get("status")) && revision instanceof Integer version && version>=0)
                row.put("weeklyRevision",version);
        }
    }

    // Existing summaries store "code · name → date start–end room". Names can contain both delimiters.
    // Require a unique boundary matching the validated proposal. Leave unfamiliar historical formats unlabeled.
    private static void addLegacyCourse(Map<String,Object> row,Slot first) {
        String summary=(String)row.get("summary");
        int codeEnd=summary.indexOf(" · ");
        if (codeEnd<1) return;
        String boundary=" → "+first.date()+" "+first.start()+"–"+first.end()+" ";
        int nameEnd=summary.indexOf(boundary);
        if (nameEnd<=codeEnd+3 || nameEnd!=summary.lastIndexOf(boundary)) return;
        String code=summary.substring(0,codeEnd);
        String name=summary.substring(codeEnd+3,nameEnd).strip();
        if (!code.matches("[A-Z0-9-]{2,20}") || name.isEmpty() || CourseName.tooLong(name)) return;
        row.put("submittedCourseName",name);
        row.put("submittedSubjectCode",code);
    }

    private static final List<String> COURSE_FIELDS=List.of("course_id","courseName","sectionCode",
            "subjectCode","submittedCourseName","submittedSubjectCode");

    private record ApprovalQuery(String day,String keyword) {
        // Match JavaScript String.trim() in approvalMatches, including non-breaking
        // spaces copied after '#' and a pasted byte order mark. Keep interior spaces.
        private static boolean padding(char c) {
            return c>='\t' && c<='\r' || Character.isSpaceChar(c) || c=='\ufeff';
        }

        private static String trim(String input) {
            int start=0, end=input.length();
            while (start<end && padding(input.charAt(start))) start++;
            while (end>start && padding(input.charAt(end-1))) end--;
            return input.substring(start,end);
        }

        static ApprovalQuery parse(String query) {
            String value=query==null ? "" : trim(query);
            if (value.isEmpty() || value.codePointCount(0,value.length())>120)
                throw ValidationEx.field("approvedQuery",null,"请填写 1 至 120 个字符");
            if (value.startsWith("#")) {
                value=trim(value.substring(1));
                if (value.isEmpty()) throw ValidationEx.field("approvedQuery",null,"请在 # 后输入课程名或编号");
            } else {
                String day=value.replaceFirst("^(\\d{4})(\\d{2})(\\d{2})$","$1-$2-$3");
                if (day.matches("\\d{4}[-/.]\\d{1,2}[-/.]\\d{1,2}")) {
                    try {
                        if (LocalDate.parse(day).getYear()>0) return new ApprovalQuery(day,null);
                    } catch (DateTimeException invalid) {
                        // Do not fall back to a course-name match for impossible calendar dates.
                    }
                    throw ValidationEx.field("approvedQuery",null,"日期无效，请输入八位数字或 YYYY-MM-DD");
                }
            }
            return new ApprovalQuery(null,value.toLowerCase(Locale.ROOT));
        }

        boolean matches(Map<String,Object> row) {
            if (!(row.get("approvedDates") instanceof List<?> dates)) return false;
            if (day!=null) return dates.contains(day);
            for (String field:COURSE_FIELDS) {
                if (row.get(field) instanceof String s && s.toLowerCase(Locale.ROOT).contains(keyword)) return true;
            }
            return false;
        }
    }

    private Map<String,RetrySource> joinedSources(List<Map<String,Object>> rows) {
        var sources=new HashMap<String,RetrySource>();
        for (var row:rows) {
            String id=(String)row.get("parent_id");
            if (id!=null) sources.put(id,new RetrySource((String)row.get("parent_actor"),
                    (String)row.get("parent_teacher"),(String)row.get("parent_term"),(String)row.get("parent_course"),
                    (Integer)row.get("parent_version"),(String)row.get("parent_slot")));
        }
        return sources;
    }

    // Keep this expression identical to the MySQL functional index in V14. Use the original
    // column, so old teaching databases without the index still return the same candidates.
    private static final String APPROVAL_DAY_KEY="""
            CAST(CASE
                WHEN CHAR_LENGTH(r.proposed_slot)-CHAR_LENGTH(REPLACE(REPLACE(r.proposed_slot,'[',''),'{',''))>=100 THEN '?'
                WHEN JSON_VALID(r.proposed_slot) THEN CASE
                    WHEN CHAR_LENGTH(JSON_VALUE(r.proposed_slot,'$.date'))=10 AND JSON_VALUE(r.proposed_slot,'$.date') LIKE '____-__-__'
                        THEN CONCAT('D',JSON_VALUE(r.proposed_slot,'$.date'))
                    WHEN CHAR_LENGTH(JSON_VALUE(r.proposed_slot,'$.firstDate'))=10 AND JSON_VALUE(r.proposed_slot,'$.firstDate') LIKE '____-__-__'
                        THEN CONCAT('W',JSON_VALUE(r.proposed_slot,'$.firstDate'))
                    ELSE '?' END
                ELSE '?' END AS CHAR(11) CHARACTER SET utf8mb4)
            """;

    // Include unrecognized formats. A key only narrows candidates, never proves approval.
    static List<String> approvalDayKeys(LocalDate day) {
        var keys=new ArrayList<String>(MAX_WEEKS+2);
        keys.add("?");
        keys.add("D"+day);
        for (int i=0;i<MAX_WEEKS;i++) keys.add("W"+day.minusWeeks(i));
        return keys;
    }

    // Both a full scan and an open_key IS NULL lookup still evaluate the date per row.
    // Keep the original indexed expression for idx_approval_day and unfamiliar plans.
    static boolean useLiteralDayPrefilter(List<Map<String,Object>> plan) {
        return plan.stream().anyMatch(row->"r".equals(row.get("table")) &&
                ("open_key".equals(row.get("key")) || row.get("key")==null && "ALL".equals(row.get("type"))));
    }

    enum DayRead {
        EXPRESSION, LITERAL, LITERAL_WITHOUT_OPEN_KEY;

        boolean usesLiteral() {
            return this!=EXPRESSION;
        }
    }

    // A large NULL range on the secondary key can require one extra clustered read
    // per application. Only skip it for the matching root-table plan. The estimate
    // is a cost heuristic, never a bound on the rows returned or checked.
    private static final int LARGE_OPEN_RANGE=1_000;

    static DayRead dayRead(List<Map<String,Object>> plan) {
        if (!useLiteralDayPrefilter(plan)) return DayRead.EXPRESSION;
        for (var row:plan) {
            if ("r".equals(row.get("table")) && "open_key".equals(row.get("key"))
                    && row.get("rows") instanceof Number n && n.longValue()>=LARGE_OPEN_RANGE)
                return DayRead.LITERAL_WITHOUT_OPEN_KEY;
        }
        return DayRead.LITERAL;
    }

    private String approvedSql(int keyCount,DayRead strategy) {
        String parentFields=mysql?"""
                ,p.request_id AS parent_id,p.actor_id AS parent_actor,p.teacher_id AS parent_teacher,
                p.term_id AS parent_term,p.course_id AS parent_course,p.session_version AS parent_version,
                p.proposed_slot AS parent_slot
                """:"";
        // A valid retry always has a nonnegative revision and a weeklyStarts array, even
        // with escaped JSON keys. Skip JSON extraction only for the parent lookup. Ordinary
        // approvals still reach Java validation. Guard JSON_VALID itself against deep nesting.
        String parentJoin=mysql?"""
                LEFT JOIN academic_request p ON p.request_id=CASE
                    WHEN r.session_version IS NULL OR r.session_version<0 OR LOCATE('[',r.proposed_slot)=0 THEN NULL
                    WHEN CHAR_LENGTH(r.proposed_slot)-CHAR_LENGTH(REPLACE(REPLACE(r.proposed_slot,'[',''),'{',''))>=100
                        THEN NULL
                    WHEN JSON_VALID(r.proposed_slot) THEN JSON_VALUE(r.proposed_slot,'$.retryOf' RETURNING CHAR(32))
                    END
                    AND p.kind='EXTRA' AND p.actor_role='TEACHER' AND p.status='REJECTED'
                    AND p.open_key IS NULL AND p.session_id IS NULL
                """:"";
        String keys=String.join(",",Collections.nCopies(keyCount,"?"));
        String dayFilter=keyCount==0?"":"AND "+APPROVAL_DAY_KEY+" IN ("+keys+")";
        // Admit a literal date as an unverified '?' candidate.
        // A room can contain the date. Escapes and later weeks still need the original key.
        if (strategy.usesLiteral()) dayFilter="AND CASE WHEN LOCATE(CAST(? AS BINARY),CAST(r.proposed_slot AS BINARY))>0 "+
                "THEN '?' ELSE "+APPROVAL_DAY_KEY+" END IN ("+keys+")";
        String indexHint=strategy==DayRead.LITERAL_WITHOUT_OPEN_KEY?" IGNORE INDEX (open_key)":"";
        // The lookup is by the complete course primary key. Keep a direct
        // lookup even when the first statistics sample favors a table scan.
        String courseLookup=mysql && keyCount>0?" FORCE INDEX FOR JOIN (PRIMARY)":"";
        return """
                SELECT r.request_id,r.kind,r.status,r.summary,r.submitted_at,r.course_id,r.term_id,
                       r.actor_id,r.actor_role,r.teacher_id,r.proposed_slot,r.session_version,r.open_key,
                       c.name AS course_name,c.code AS section_code,o.subject_code,r.submitted_name,r.submitted_code
                %s
                FROM academic_request r%s
                LEFT JOIN campus_offering o ON o.course_id=r.course_id AND o.term_id=r.term_id
                LEFT JOIN course c%s ON c.course_id=o.course_id
                %s
                WHERE r.kind='EXTRA' AND r.status='APPROVED' AND r.open_key IS NULL AND r.session_id IS NULL
                  AND r.actor_role='TEACHER' AND r.teacher_id=r.actor_id
                %s
                ORDER BY r.submitted_at DESC,r.request_id DESC
                """.formatted(parentFields,indexHint,courseLookup,parentJoin,dayFilter);
    }

    // The selected labels are fixed for a result set. Resolve them once instead of building
    // a second, case-insensitive index for each row. Retain Spring's original timestamp mapping.
    private static String[] approvalColumns(ResultSet rs) throws SQLException {
        var metadata=rs.getMetaData();
        var columns=new String[metadata.getColumnCount()];
        for (int i=0;i<columns.length;i++)
            columns[i]=JdbcUtils.lookupColumnName(metadata,i+1).toLowerCase(Locale.ROOT);
        return columns;
    }

    private static Map<String,Object> approvalRow(ResultSet rs,String[] columns) throws SQLException {
        var row=new HashMap<String,Object>(32);
        for (int i=0;i<columns.length;i++) {
            Object value=switch (columns[i]) {
                case "submitted_at","session_version","parent_version" -> JdbcUtils.getResultSetValue(rs,i+1);
                default -> rs.getString(i+1);
            };
            // Parent columns are the final block of a left join. No parent id
            // means there is no corresponding row to decode.
            if (value==null && columns[i].equals("parent_id")) break;
            if (value!=null) row.put(columns[i],value);
        }
        return row;
    }

    private static MessageDigest versionDigest() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException impossible) {
            throw new IllegalStateException(impossible);
        }
    }

    Map<String,Object> searchApproved(CurrentUser viewer,String query,int page) {
        if (!ScheduleStore.admin(viewer)) throw AuthContext.forbidden();
        var filter=ApprovalQuery.parse(query);
        final int size=25;
        PageWindow.of(page,size,0);
        List<String> dayKeys=mysql && filter.day!=null?approvalDayKeys(LocalDate.parse(filter.day)):List.of();
        String sql=approvedSql(dayKeys.size(),DayRead.EXPRESSION);
        DayRead strategy=dayKeys.isEmpty()?DayRead.EXPRESSION:dayRead(
                db.queryForList("EXPLAIN FORMAT=TRADITIONAL "+sql,dayKeys.toArray()));
        if (strategy.usesLiteral()) sql=approvedSql(dayKeys.size(),strategy);
        // Sort once. Keep one validation batch and the requested and last (clamped) pages.
        // The version covers the complete ordered public result, including off-page edits.
        return db.query(sql,ps->{
            ps.setFetchSize(mysql?Integer.MIN_VALUE:500);
            int arg=1;
            if (strategy.usesLiteral()) ps.setString(arg++,filter.day);
            for (String key:dayKeys) ps.setString(arg++,key);
        },rs->{
            var version=versionDigest();
            var requested=new ArrayList<Map<String,Object>>();
            var last=new ArrayList<Map<String,Object>>();
            var columns=approvalColumns(rs);
            int total=0;
            while (true) {
                var batch=new ArrayList<Map<String,Object>>(500);
                while (batch.size()<500 && rs.next()) batch.add(approvalRow(rs,columns));
                if (batch.isEmpty()) break;
                addWeeklyDetails(batch,viewer,true);
                for (var row:batch) {
                    if (!filter.matches(row)) continue;
                    if (total%size==0) last.clear();
                    var hit=new LinkedHashMap<String,Object>();
                    for (String field:List.of("request_id","kind","status","summary","submitted_at","approvedDates"))
                        hit.put(field,row.get(field));
                    for (String field:COURSE_FIELDS) if (row.get(field)!=null) hit.put(field,row.get(field));
                    try {
                        version.update(json.writeValueAsBytes(hit));
                    } catch (JsonProcessingException ex) {
                        throw new IllegalStateException(ex);
                    }
                    if (total/size==page-1) requested.add(hit);
                    last.add(hit);
                    total++;
                }
                if (batch.size()<500) break;
            }
            var window=PageWindow.of(page,size,total);
            return Map.of("page",window,"requests",window.page()==page?requested:last,
                    "resultVersion",HexFormat.of().formatHex(version.digest()));
        });
    }

}
