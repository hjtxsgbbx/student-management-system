package com.example.sms.schedule;

import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.schedule.TimetableService.Slot;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import static com.example.sms.schedule.EnrollmentGuard.conflict;

/** The same stored proposal rules apply when submitting, displaying and approving a request. */
@Service
class ScheduleProposals {
    static final int MAX_WEEKS=52;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ObjectReader proposalReader;

    ScheduleProposals(JdbcTemplate db, ObjectMapper json) {
        this.db=db;
        this.json=json;
        this.proposalReader=json.readerFor(JsonNode.class).with(
                DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY,DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    }

    // Only the varying start minutes are repeated, so even 52 weeks fit proposed_slot.
    @JsonInclude(JsonInclude.Include.NON_NULL)
    record Weekly(LocalDate firstDate,String roomId,int duration,JsonNode weeklyStarts,String retryOf) {
        List<Slot> expand(String course) {
            if (firstDate==null || roomId==null || roomId.isBlank() || duration<1 || duration>=1440
                    || weeklyStarts==null || !weeklyStarts.isArray() || weeklyStarts.size()<2 || weeklyStarts.size()>MAX_WEEKS)
                throw ValidationEx.field("weeklyStarts",null,"请提供连续 2 至 52 周的上课时间");
            var slots=new ArrayList<Slot>();
            for (var start:weeklyStarts) {
                if (!start.isIntegralNumber() || !start.canConvertToInt() || start.intValue()<0
                        || start.intValue()>=1440-duration)
                    throw ValidationEx.field("weeklyStarts",null,"第 "+(slots.size()+1)+" 周须填写整数分钟，且不能跨日");
                var time=LocalTime.ofSecondOfDay(start.intValue()*60L);
                slots.add(new Slot(course,roomId,firstDate.plusWeeks(slots.size()),time,time.plusMinutes(duration)));
            }
            return slots;
        }
    }

    static void requireSlot(String course,Slot slot) {
        if (slot==null || course==null || course.isBlank() || !course.equals(slot.courseId())
                || slot.roomId()==null || slot.roomId().isBlank() || slot.date()==null || slot.start()==null
                || slot.end()==null || slot.start().getSecond()!=0 || slot.end().getSecond()!=0
                || slot.start().getNano()!=0 || slot.end().getNano()!=0
                || !slot.start().isBefore(slot.end()))
            throw changed();
    }

    static String extraScope(Slot first) {
        return first.courseId()+"-"+first.date()+"-"+first.start();
    }

    static String extraKey(String actor,List<Slot> slots) {
        return "EXTRA|"+actor+"|"+extraScope(slots.get(0))+(slots.size()==1?"":"|W"+slots.size());
    }

    static ApiException changed() {
        return conflict("APPLICATION_CHANGED","安排已变更、已冻结或时段无效，请核对后重新提交");
    }

    record Proposal(List<Slot> slots,String retryOf) {}

    // A legacy proposal must match the original Slot exactly. Never retry an invalid batch as one slot.
    Proposal readProposal(String course,String stored,boolean extra) {
        if (stored==null || course==null || course.isBlank()) throw changed();
        try {
            JsonNode data=proposalReader.readValue(stored);
            if (data==null || !data.isObject() || !data.path("roomId").isTextual()) throw changed();
            if (extra && data.has("weeklyStarts")) {
                boolean linked=data.has("retryOf");
                if (data.size()!=(linked?5:4) || !data.path("firstDate").isTextual() || !data.path("duration").isInt()
                        || linked && !data.path("retryOf").isTextual()) throw changed();
                var weekly=json.treeToValue(data,Weekly.class);
                return new Proposal(weekly.expand(course),weekly.retryOf);
            }
            if (data.size()!=5 || !course.equals(data.path("courseId").textValue()) || !data.path("date").isTextual()
                    || !data.path("start").isTextual() || !data.path("end").isTextual()) throw changed();
            Slot single=singleSlot(course,data);
            requireSlot(course,single);
            return new Proposal(List.of(single),null);
        } catch (JsonProcessingException | DateTimeException | ApiException ex) {
            throw changed();
        }
    }

    // Canonical single lessons are common in the archive. Only bypass the second
    // Jackson conversion for exact ASCII minutes and dates. The strict JSON tree
    // reader, field checks and requireSlot still apply to every accepted proposal.
    private Slot singleSlot(String course,JsonNode data) throws JsonProcessingException {
        String date=data.get("date").textValue();
        String start=data.get("start").textValue();
        String end=data.get("end").textValue();
        if (date.length()!=10 || date.charAt(4)!='-' || date.charAt(7)!='-'
                || !digits(date,0,4) || !digits(date,5,7) || !digits(date,8,10)
                || !minuteOnly(start) || !minuteOnly(end)) {
            return json.treeToValue(data,Slot.class);
        }
        return new Slot(course,data.get("roomId").textValue(),
                LocalDate.of(Integer.parseInt(date,0,4,10),pair(date,5),pair(date,8)),
                LocalTime.of(pair(start,0),pair(start,3)),LocalTime.of(pair(end,0),pair(end,3)));
    }

    private static boolean digits(String value,int from,int to) {
        for (int i=from;i<to;i++) if (value.charAt(i)<'0' || value.charAt(i)>'9') return false;
        return true;
    }

    private static boolean minuteOnly(String value) {
        return value.length()==5 && value.charAt(2)==':' && digits(value,0,2) && digits(value,3,5);
    }

    private static int pair(String value,int offset) {
        return (value.charAt(offset)-'0')*10+(value.charAt(offset+1)-'0');
    }

    record RetrySource(String actor,String teacher,String term,String course,Integer version,String stored) {}

    // Load the direct parents once per batch. Match the exact stored key even on case-insensitive databases.
    Map<String,RetrySource> retrySources(Set<String> ids) {
        if (ids.isEmpty()) return Map.of();
        var sources=new HashMap<String,RetrySource>();
        String placeholders=String.join(",",Collections.nCopies(ids.size(),"?"));
        db.query("""
                SELECT request_id,actor_id,teacher_id,term_id,course_id,session_version,proposed_slot
                FROM academic_request WHERE request_id IN (%s) AND kind='EXTRA' AND actor_role='TEACHER'
                    AND status='REJECTED' AND open_key IS NULL AND session_id IS NULL
                """.formatted(placeholders),rs->{
            sources.put(rs.getString(1),new RetrySource(rs.getString(2),rs.getString(3),rs.getString(4),
                    rs.getString(5),rs.getObject(6,Integer.class),rs.getString(7)));
        },ids.toArray());
        return sources;
    }

    // Writers already hold the campus lock. Recheck the immediate parent before exposing or approving a link.
    void verifyRetry(String id,String actor,String term,String course,Integer version,List<Slot> slots) {
        if (id==null) return;
        if (!id.matches("[0-9a-f]{32}")) throw changed();
        verifySource(retrySources(Set.of(id)).get(id),actor,term,course,version,slots);
    }

    void verifySource(RetrySource source,String actor,String term,String course,Integer version,List<Slot> slots) {
        if (source==null || version==null || version<0 || slots.size()<2 || !actor.equals(source.actor)
                || !actor.equals(source.teacher) || !term.equals(source.term) || !course.equals(source.course)
                || !version.equals(source.version)) throw changed();
        var original=readProposal(course,source.stored,true).slots;
        // Weekly proposals repeat the date interval, room and duration. Only start times may differ.
        Slot before=original.get(0), after=slots.get(0);
        if (original.size()!=slots.size() || !before.date().equals(after.date()) || !before.roomId().equals(after.roomId())
                || before.end().toSecondOfDay()-before.start().toSecondOfDay()
                !=after.end().toSecondOfDay()-after.start().toSecondOfDay()) throw changed();
    }

}
