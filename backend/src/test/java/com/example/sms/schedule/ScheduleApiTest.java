package com.example.sms.schedule;

import static org.assertj.core.api.Assertions.assertThat;

import com.example.sms.ApiTestSupport;
import com.example.sms.common.Times;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.BooleanNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class ScheduleApiTest extends ApiTestSupport {
    private static final String BASE = "/api/schedule";
    private static final String SESSIONS = BASE + "/sessions";
    private static final String REQUESTS = "/api/academic/requests";
    private static final String ENROLL = BASE + "/enroll/";
    private static final String MEMBERS = "/api/teacher/courses/sc4/members";
    private String teacher;
    private String student;

    @BeforeEach
    void setup() throws Exception {
        teacher = teacherToken();
        student = studentToken();
        jdbc.update("INSERT INTO campus_term VALUES ('testing','排课测试','2024-01-01','2099-12-31')");
        for (int i = 1; i <= 5; i++) {
            jdbc.update("""
                    INSERT INTO course(course_id,code,name,owner_teacher_id,created_at)
                    VALUES (?,?,?,?,CURRENT_TIMESTAMP)
                    """, "sc" + i, "SC-" + i, "课程" + i, i == 5 ? "t_02" : "t_01");
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?, 'testing', ?, 2, ?)", "sc" + i, "SC-" + i, i == 4 ? 1 : 20);
        }
        jdbc.update("INSERT INTO campus_room VALUES ('rm1','实验室甲',50), ('rm2','实验室乙',1)");
        for (String course : List.of("sc1","sc2","sc5")) {
            ok(postReq("/api/teacher/courses/" + course + "/members", course.equals("sc5") ? teacher2Token() : teacher,
                    "{\"studentId\":\"stu_0101\"}"));
        }
        ok(postReq("/api/teacher/courses/sc1/members", teacher, "{\"studentId\":\"stu_0102\"}"));
    }

    @Test
    void approvalClockUsesOneFreshSchoolTimestampWithoutCourseData() throws Exception {
        var before = Times.now();
        JsonNode clock = ok(getReq(BASE + "/clock", teacher));
        var after = Times.now();
        assertThat(clock.size()).isEqualTo(2);
        var sampled = LocalDate.parse(clock.path("today").asText())
                .atTime(LocalTime.parse(clock.path("localTime").asText()));
        assertThat(sampled).isBetween(before, after);
        expect(401, getReq(BASE + "/clock", null));
    }

    private static final String LOG_QUERY = "/api/campus/history?kind=log&q=";
    private static final String BY_SESSION = "/api/campus/history?kind=creationSession&q=";
    private static final String BY_APPLICATION = "/api/campus/history?kind=creationApplication&q=";

    private JsonNode creation(String url, String admin) throws Exception {
        var rows = ok(getReq(url, admin)).get("rows");
        assertThat(rows).hasSize(1);
        return rows.get(0);
    }

    private List<String> savedIds() {
        return jdbc.queryForList("SELECT session_id FROM campus_session WHERE course_id='sc1' ORDER BY session_date",
                String.class);
    }

    private List<String> auditRefs(String eventId, String kind) {
        return jdbc.queryForList("SELECT ref_id FROM schedule_log_ref WHERE event_id=? AND ref_kind=? ORDER BY ref_id",
                String.class, eventId, kind);
    }

    private int auditCount() {
        return jdbc.queryForObject("SELECT COUNT(*) FROM campus_log WHERE action_name IN ('直接排课','批准补课')",
                Integer.class);
    }

    @Test
    void scheduleAuditKeepsAllHundredLessonsInOneSearchableRecord() throws Exception {
        String admin = login("admin01");
        String[] rows = new String[100];
        for (int i = 0; i < rows.length; i++) {
            rows[i] = slot(1, 1, 1).replace("2030-03-01", LocalDate.of(2030, 3, 1).plusDays(i).toString());
        }
        var request = postReq(SESSIONS, teacher, batch("CLASS", false, rows));
        JsonNode saved = ok(request).get("saved");
        String requestId = request.andReturn().getResponse().getHeader("X-Request-ID");
        assertThat(saved).hasSize(100);
        assertThat(auditRefs(requestId, "S")).containsExactlyInAnyOrderElementsOf(savedIds());
        assertThat(auditRefs(requestId, "A")).isEmpty();
        assertThat(auditCount()).isEqualTo(1);
        String details = "请求号=" + requestId + " | 申请号=- | 类型=CLASS | 课次=" + String.join(",", savedIds());
        assertThat(details.length()).isBetween(3300, 4096);
        JsonNode row = ok(getReq(LOG_QUERY + saved.get(99).asText(), admin)).at("/rows/0");
        assertThat(row.path("event_id").asText()).isEqualTo(requestId);
        assertThat(row.path("actor").asText()).isEqualTo("TEACHER · t_01");
        assertThat(row.path("action_name").asText()).isEqualTo("直接排课");
        assertThat(row.path("details").asText()).isEqualTo(details);
        for (int index : List.of(0, 49, 99)) {
            var entry = creation(BY_SESSION + saved.get(index).asText(), admin);
            assertThat(entry.size()).isEqualTo(7);
            assertThat(entry.path("requestId").asText()).isEqualTo(requestId);
            assertThat(entry.path("actor").asText()).isEqualTo("TEACHER · t_01");
            assertThat(entry.path("action").asText()).isEqualTo("直接排课");
            assertThat(entry.path("createdAt").asText()).isNotBlank();
            assertThat(entry.path("applicationId").isNull()).isTrue();
            assertThat(entry.path("sessionIds")).isEqualTo(saved);
            assertThat(entry.path("sessionType").asText()).isEqualTo("CLASS");
        }
        expect(403, getReq(LOG_QUERY + requestId, teacher));
        expect(403, getReq(LOG_QUERY + requestId, student));
    }

    @Test
    void scheduleAuditUsesServerIdAndRoleForDirectExam() throws Exception {
        String forged = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        var action = mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post(SESSIONS)
                .header("Authorization", "Bearer " + teacher)
                .header("X-Request-ID", forged)
                .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                .content(batch("EXAM", false, slot(1,1,1))));
        String sid = ok(action).at("/saved/0").asText();
        String requestId = action.andReturn().getResponse().getHeader("X-Request-ID");
        assertThat(requestId).matches("[0-9a-f]{32}").isNotEqualTo(forged);
        assertThat(auditCount()).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT details FROM campus_log WHERE event_id=? AND actor=?",
                String.class, requestId, "TEACHER · t_01"))
                .isEqualTo("请求号=" + requestId + " | 申请号=- | 类型=EXAM | 课次=" + sid);
        String admin = login("admin01");
        // An unrelated log can contain the entire audit text. A malformed audit must also be ignored.
        for (int i = 1; i <= 4; i++) {
            String event = String.valueOf(i).repeat(32);
            String details = "请求号=" + (i == 2 ? forged : event) + " | 申请号=- | 类型=EXAM | 课次=" + sid;
            jdbc.update("INSERT INTO campus_log VALUES (?, 'TEACHER · t_01', ?, ?, CURRENT_TIMESTAMP)",
                    event, switch (i) {
                        case 1 -> "修改未归档课程";
                        case 3 -> "批准补课";
                        default -> "直接排课";
                    }, i == 4 ? details + ",bad" : details);
            // An index hit never bypasses validation of the immutable log payload.
            jdbc.update("INSERT INTO schedule_log_ref(event_id, ref_kind, ref_id) VALUES (?, 'S', ?)", event, sid);
        }
        var entry = creation(BY_SESSION + sid, admin);
        assertThat(entry.path("requestId").asText()).isEqualTo(requestId);
        assertThat(entry.path("sessionType").asText()).isEqualTo("EXAM");
        assertThat(auditRefs(requestId, "S")).containsExactly(sid);
        assertThat(ok(getReq(BY_SESSION + sid + "&end=1999-01-01", admin)).get("rows")).isEmpty();
        jdbc.update("DELETE FROM campus_log WHERE event_id=?", requestId);
        assertThat(auditRefs(requestId, "S")).isEmpty();
        assertThat(ok(getReq(BY_SESSION + sid, admin)).get("rows")).isEmpty();
        assertThat(ok(getReq(BY_SESSION + sid.substring(0, 24), admin)).get("rows")).isEmpty();
        assertThat(ok(getReq(BY_SESSION + requestId, admin)).get("rows")).isEmpty();
    }

    @Test
    void scheduleAuditLinksApprovedSeriesToDecisionAndNewSessions() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        String id = ok(postReq(REQUESTS, teacher, weeklyExtra("[540,795,600]").toString())).get("id").asText();
        assertThat(auditCount()).isZero();
        var approval = postReq(REQUESTS + "/" + id + "/decision", admin,
                "{\"action\":\"APPROVE\",\"version\":1,\"note\":\"已核对实验室安排\"}");
        ok(approval);
        String requestId = approval.andReturn().getResponse().getHeader("X-Request-ID");
        assertThat(savedIds()).hasSize(3);
        assertThat(auditCount()).isEqualTo(1);
        JsonNode row = ok(getReq(LOG_QUERY + id, admin)).at("/rows/0");
        assertThat(row.path("event_id").asText()).isEqualTo(requestId);
        assertThat(row.path("actor").asText()).isEqualTo("ADMIN · adm_01");
        assertThat(row.path("action_name").asText()).isEqualTo("批准补课");
        assertThat(row.path("details").asText()).isEqualTo("请求号=" + requestId
                + " | 申请号=" + id + " | 类型=CLASS | 课次=" + String.join(",", savedIds()));
        assertThat(auditRefs(requestId, "A")).containsExactly(id);
        assertThat(auditRefs(requestId, "S")).containsExactlyInAnyOrderElementsOf(savedIds());
        var entry = creation(BY_APPLICATION + id, admin);
        assertThat(entry.path("applicationId").asText()).isEqualTo(id);
        assertThat(entry.path("action").asText()).isEqualTo("批准补课");
        assertThat(entry.path("actor").asText()).isEqualTo("ADMIN · adm_01");
        assertThat(entry.path("requestId").asText()).isEqualTo(requestId);
        assertThat(entry.path("sessionType").asText()).isEqualTo("CLASS");
        assertThat(entry.path("sessionIds")).isEqualTo(om.valueToTree(savedIds()));
        String sid = savedIds().get(1);
        assertThat(creation(BY_SESSION + sid, admin)).isEqualTo(entry);
        assertThat(ok(getReq(BY_SESSION + id, admin)).get("rows")).isEmpty();
        assertThat(ok(getReq(BY_APPLICATION + sid, admin)).get("rows")).isEmpty();
        decision(id, admin, "APPROVE", 409);
        assertThat(auditCount()).isEqualTo(1);
    }

    @Test
    void scheduleAuditSkipsPreviewAndRejectedBatch() throws Exception {
        String admin = login("admin01");
        for (String lookup : List.of(BY_SESSION, BY_APPLICATION)) {
            expect(401, getReq(lookup + "ss_a", null));
            expect(403, getReq(lookup + "ss_a", teacher));
            expect(403, getReq(lookup + "ss_a", student));
            assertThat(ok(getReq(lookup + "ss_a", admin)).get("rows")).isEmpty();
            for (String invalid : List.of("", "a,b", "-", "a".repeat(33))) {
                expect(400, getReq(lookup + invalid, admin));
            }
        }
        ok(postReq(SESSIONS, teacher, batch("CLASS", true, slot(1,1,1))));
        assertThat(auditCount()).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM schedule_log_ref", Integer.class)).isZero();
        create(1, 1);
        assertThat(auditCount()).isEqualTo(1);
        expect(409, postReq(SESSIONS, teacher, batch("CLASS", false, slot(1,1,2), slot(1,1,1))));
        assertThat(savedIds()).hasSize(1);
        assertThat(auditCount()).isEqualTo(1);
        assertThat(jdbc.queryForList("SELECT ref_id FROM schedule_log_ref", String.class)).isEqualTo(savedIds());
    }

    private String slot(int c, int room, int day) {
        return """
                {"courseId":"sc%d","roomId":"rm%d","date":"2030-03-%02d","start":"09:00","end":"11:00"}
                """.formatted(c, room, day).strip();
    }

    private String batch(String kind, boolean preview, String... rows) {
        return "{\"kind\":\"" + kind + "\",\"preview\":" + preview + ",\"rows\":[" + String.join(",", rows) + "]}";
    }

    private String create(int course, int day) throws Exception {
        return ok(postReq(SESSIONS, teacher, batch("CLASS", false, slot(course,1,day)))).at("/saved/0").asText();
    }

    private void requireApproval(String admin) throws Exception {
        ok(putReq("/api/academic/policies", admin, """
                {"termId":"testing","version":0,"requireApproval":true}
                """));
    }

    private String moveSearch(String id, String target) {
        return """
                {"slot":%s,"sessionId":"%s","weeks":1,"version":1}
                """.formatted(target, id);
    }

    private String withKind(String query, String kind) throws Exception {
        return ((ObjectNode) om.readTree(query)).put("kind", kind).toString();
    }

    private ObjectNode weeklyExtra(String starts) throws Exception {
        return (ObjectNode) om.readTree("""
                {"kind":"EXTRA","courseId":"sc1","expectedCode":"SC-1","expectedRevision":0,
                 "slot":%s,"weeklyStarts":%s,"reason":"实验室检修后补齐实验课"}
                """.formatted(slot(1, 1, 1), starts));
    }

    private JsonNode decision(String id, String actor, String action, int status) throws Exception {
        return expect(status, postReq(REQUESTS + "/" + id + "/decision", actor, """
                {"action":"%s","version":1,"note":"已核对实验室安排"}
                """.formatted(action)));
    }

    private JsonNode deskRequest(String actor, String id) throws Exception {
        for (JsonNode row : ok(getReq("/api/academic", actor)).get("requests")) {
            if (row.path("request_id").asText().equals(id)) return row;
        }
        return null;
    }

    private void assertNoApprovalSearchFields(JsonNode row) {
        for (String field : List.of("approvedDates", "courseName", "subjectCode", "sectionCode",
                "course_name", "subject_code", "section_code"))
            assertThat(row.has(field)).as(field).isFalse();
    }

    private List<String> scheduledLessons() {
        return jdbc.query("""
                SELECT session_date,starts_at,ends_at,room_id,kind
                FROM campus_session WHERE course_id='sc1' ORDER BY session_date
                """, (rs, i) -> rs.getObject(1, LocalDate.class) + " " + rs.getObject(2, LocalTime.class)
                + "-" + rs.getObject(3, LocalTime.class) + " " + rs.getString(4) + " " + rs.getString(5));
    }

    @Test
    void weeklyExtraIsReviewedAsOneRequestAndApprovalRechecksWeekThreeAtomically() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        String body = weeklyExtra("[540,795,600]").toString();
        JsonNode submitted = ok(postReq(REQUESTS, teacher, body));
        String id = submitted.get("id").asText();
        assertThat(submitted.get("status").asText()).isEqualTo("OFFICE");
        assertThat(scheduledLessons()).isEmpty();
        expect(409, postReq(REQUESTS, teacher, body));
        JsonNode review = deskRequest(admin, id);
        assertThat(review.get("actor_id").asText()).isEqualTo("t_01");
        assertThat(review.get("actor_name").asText()).isEqualTo("李明");
        assertThat(review.get("actor_role").asText()).isEqualTo("TEACHER");
        assertThat(review.get("course_id").asText()).isEqualTo("sc1");
        assertThat(review.get("reason").asText()).isEqualTo("实验室检修后补齐实验课");
        assertThat(review.has("proposed_slot")).isFalse();
        assertNoApprovalSearchFields(review);
        JsonNode weeks = review.get("weeklySlots");
        assertThat(weeks).hasSize(3);
        assertThat(deskRequest(teacher, id).get("weeklySlots")).isEqualTo(weeks);
        List<LocalTime> times = List.of(LocalTime.of(9, 0), LocalTime.of(13, 15), LocalTime.of(10, 0));
        for (int i = 0; i < times.size(); i++) {
            JsonNode lesson = weeks.get(i);
            assertThat(lesson.get("date").asText()).isEqualTo(LocalDate.of(2030, 3, 1).plusWeeks(i).toString());
            assertThat(LocalTime.parse(lesson.get("start").asText())).isEqualTo(times.get(i));
            assertThat(LocalTime.parse(lesson.get("end").asText())).isEqualTo(times.get(i).plusHours(2));
            assertThat(lesson.get("roomId").asText()).isEqualTo("rm1");
            assertThat(lesson.get("roomName").asText()).isEqualTo("实验室甲");
        }

        String blocker = ok(postReq(SESSIONS, admin, batch("CLASS", false, slot(5, 1, 15)))).at("/saved/0").asText();
        JsonNode conflict = decision(id, admin, "APPROVE", 409);
        assertThat(conflict.get("error").asText()).isEqualTo("SCHEDULE_CONFLICT");
        assertThat(conflict.at("/conflicts/0/row").asInt()).isEqualTo(3);
        assertThat(scheduledLessons()).isEmpty();
        assertThat(jdbc.queryForObject("""
                SELECT COUNT(*) FROM academic_request WHERE request_id=? AND status='OFFICE'
                AND version=1 AND open_key IS NOT NULL AND decision IS NULL
                """, Integer.class, id)).isOne();
        ok(putReq(SESSIONS + "/" + blocker, admin, "{\"version\":1,\"slot\":" + slot(5, 1, 16) + "}"));
        assertThat(decision(id, admin, "APPROVE", 200).get("status").asText()).isEqualTo("APPROVED");
        decision(id, admin, "APPROVE", 409);
        assertThat(scheduledLessons()).containsExactly("2030-03-01 09:00-11:00 rm1 CLASS",
                "2030-03-08 13:15-15:15 rm1 CLASS", "2030-03-15 10:00-12:00 rm1 CLASS");
        JsonNode approved = deskRequest(admin, id);
        assertThat(approved.get("approvedDates")).isEqualTo(om.valueToTree(List.of("2030-03-01", "2030-03-08", "2030-03-15")));
        assertThat(approved.get("weeklySlots")).isEqualTo(weeks);
        JsonNode own = deskRequest(teacher, id);
        assertNoApprovalSearchFields(own);
        assertThat(own.get("weeklySlots")).isEqualTo(weeks);
        for (String actor : List.of(student, teacher2Token())) assertThat(deskRequest(actor, id)).isNull();
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", """
                {"firstDate":"2030-03-01","roomId":"rm1","duration":120,"weeklyStarts":[540,null,600]}
                """, id);
        JsonNode damaged = deskRequest(admin, id);
        assertThat(damaged.has("approvedDates")).isFalse();
        assertThat(damaged.has("weeklySlots")).isFalse();
    }

    @Test
    void weeklyExtraLimitsAccessAndWithdrawalOrRejectionNeverSchedulesLessons() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        String body = weeklyExtra("[540,630]").toString();
        String peer = teacher2Token();
        for (String actor : List.of(student, peer)) expect(403, postReq(REQUESTS, actor, body));
        String id = ok(postReq(REQUESTS, teacher, body)).get("id").asText();
        for (String actor : List.of(student, peer)) {
            assertThat(deskRequest(actor, id)).isNull();
            decision(id, actor, "WITHDRAW", 403);
        }
        decision(id, teacher, "APPROVE", 403);
        assertThat(decision(id, teacher, "WITHDRAW", 200).get("status").asText()).isEqualTo("WITHDRAWN");
        decision(id, admin, "APPROVE", 409);
        String next = ok(postReq(REQUESTS, teacher, body)).get("id").asText();
        assertThat(decision(next, admin, "REJECT", 200).get("status").asText()).isEqualTo("REJECTED");
        assertNoApprovalSearchFields(deskRequest(admin, id));
        assertNoApprovalSearchFields(deskRequest(admin, next));
        decision(next, admin, "APPROVE", 409);
        assertThat(scheduledLessons()).isEmpty();
    }

    @Test
    void rejectedWeeklyExtraExposesOnlyTheApplicantsOriginalRevisionAndKeepsBothReceipts() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        jdbc.update("UPDATE campus_offering SET revision=7 WHERE course_id='sc1'");
        ObjectNode body = weeklyExtra("[540,630]").put("expectedRevision", 7);
        ObjectNode single = body.deepCopy().without("weeklyStarts");
        String one = ok(postReq(REQUESTS, teacher, single.toString())).get("id").asText();
        decision(one, admin, "REJECT", 200);
        assertThat(deskRequest(teacher, one).has("weeklyRevision")).isFalse();
        jdbc.update("UPDATE academic_request SET proposed_slot='{}' WHERE request_id=?", one);
        JsonNode invalid = deskRequest(teacher, one);
        assertThat(invalid.has("weeklySlots")).isFalse();
        assertThat(invalid.has("weeklyRevision")).isFalse();

        String id = ok(postReq(REQUESTS, teacher, body.toString())).get("id").asText();
        JsonNode pending = deskRequest(teacher, id);
        assertThat(pending.has("weeklyRevision")).isFalse();
        decision(id, admin, "REJECT", 200);
        String lookup = "/api/academic?requestId=" + id;
        JsonNode rejected = deskRequest(teacher, id);
        assertThat(rejected.path("status").asText()).isEqualTo("REJECTED");
        assertThat(rejected.path("weeklyRevision").isInt()).isTrue();
        assertThat(rejected.get("weeklyRevision").intValue()).isEqualTo(7);
        assertThat(rejected.get("weeklySlots")).hasSize(2);
        assertThat(ok(getReq(lookup, teacher)).at("/requests/0")).isEqualTo(rejected);
        JsonNode office = ok(getReq(lookup, admin)).at("/requests/0");
        assertThat(office.get("weeklySlots")).isEqualTo(rejected.get("weeklySlots"));
        assertThat(office.has("weeklyRevision")).isFalse();
        for (JsonNode receipt : List.of(invalid, pending, rejected, office)) {
            assertThat(receipt.has("session_version")).isFalse();
            assertThat(receipt.has("proposed_slot")).isFalse();
            assertThat(receipt.has("open_key")).isFalse();
        }
        for (String actor : List.of(student, teacher2Token()))
            assertThat(ok(getReq(lookup, actor)).get("requests")).isEmpty();

        ObjectNode revised = weeklyExtra("[540,720]").put("expectedRevision", rejected.get("weeklyRevision").intValue())
                .put("reason", "第二周改到中午").put("retryOf", id);
        String next = ok(postReq(REQUESTS, teacher, revised.toString())).get("id").asText();
        assertThat(next).isNotEqualTo(id);
        assertThat(deskRequest(teacher, next).path("status").asText()).isEqualTo("OFFICE");
        assertThat(rejected.has("retryOf")).isFalse();
        assertThat(deskRequest(admin, next).path("retryOf").asText()).isEqualTo(id);
        assertThat(om.readTree(jdbc.queryForObject("SELECT proposed_slot FROM academic_request WHERE request_id=?",
                String.class, next)).path("retryOf").asText()).isEqualTo(id);
        assertThat(scheduledLessons()).isEmpty();
        decision(next, admin, "APPROVE", 200);
        assertThat(deskRequest(teacher, next).has("weeklyRevision")).isFalse();
        for (String actor : List.of(teacher, admin))
            assertThat(ok(getReq("/api/academic?requestId=" + next, actor)).at("/requests/0/retryOf").asText()).isEqualTo(id);
        for (String actor : List.of(student, teacher2Token()))
            assertThat(ok(getReq("/api/academic?requestId=" + next, actor)).get("requests")).isEmpty();
        assertThat(scheduledLessons()).containsExactly("2030-03-01 09:00-11:00 rm1 CLASS", "2030-03-08 12:00-14:00 rm1 CLASS");

        jdbc.update("UPDATE campus_offering SET revision=revision+1 WHERE course_id='sc1'");
        assertThat(ok(getReq(lookup, teacher)).at("/requests/0")).isEqualTo(rejected);
        assertThat(expect(409, postReq(REQUESTS, teacher, revised.toString())).path("error").asText())
                .isEqualTo("OFFERING_CHANGED");
        assertThat(deskRequest(teacher, id)).isEqualTo(rejected);
    }

    @Test
    void weeklyRetryRequiresExactRejectedReceiptMatchingOwnerOfferingAndSeries() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        ObjectNode body = weeklyExtra("[540,630]");
        ObjectNode single = body.deepCopy().without("weeklyStarts");
        String one = ok(postReq(REQUESTS, teacher, single.toString())).get("id").asText();
        decision(one, admin, "REJECT", 200);
        String id = ok(postReq(REQUESTS, teacher, body.toString())).get("id").asText();
        ObjectNode retry = weeklyExtra("[600,720]").put("retryOf", id);
        retry.withObject("/slot").put("start", "10:00").put("end", "12:00");
        expect(409, postReq(REQUESTS, teacher, retry.toString()));
        decision(id, admin, "REJECT", 200);
        expect(400, postReq(REQUESTS, teacher, single.put("retryOf", id).toString()));
        for (String source : List.of(one, id + " ", "0".repeat(32), "A" + id.substring(1)))
            expect(409, postReq(REQUESTS, teacher, retry.deepCopy().put("retryOf", source).toString()));
        for (String wrong : List.of(retry.toString().replace("sc1", "sc2").replace("SC-1", "SC-2"),
                retry.toString().replace("rm1", "rm2"), retry.toString().replace("2030-03-01", "2030-03-02"),
                retry.toString().replace("12:00", "12:15"), retry.toString().replace("[600,720]", "[600,720,840]")))
            expect(409, postReq(REQUESTS, teacher, wrong));
        jdbc.update("UPDATE academic_request SET actor_id='t_02' WHERE request_id=?", id);
        expect(409, postReq(REQUESTS, teacher, retry.toString()));
        jdbc.update("UPDATE academic_request SET actor_id='t_01',session_version=1 WHERE request_id=?", id);
        expect(409, postReq(REQUESTS, teacher, retry.toString()));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM academic_request WHERE term_id='testing'", Integer.class)).isEqualTo(2);
        jdbc.update("UPDATE academic_request SET session_version=0 WHERE request_id=?", id);
        String next = ok(postReq(REQUESTS, teacher, retry.toString())).get("id").asText();
        assertThat(deskRequest(teacher, next).path("retryOf").asText()).isEqualTo(id);
        jdbc.update("UPDATE academic_request SET actor_id='t_02' WHERE request_id=?", id);
        assertThat(deskRequest(teacher, next).has("retryOf")).isFalse();
        decision(next, admin, "APPROVE", 409);
        assertThat(scheduledLessons()).isEmpty();
    }

    @Test
    void weeklyExtraRequiresCurrentOfferingAndApprovalPolicyAtSubmissionAndDecision() throws Exception {
        String admin = login("admin01");
        ObjectNode body = weeklyExtra("[540,630]");
        expect(409, postReq(REQUESTS, teacher, body.toString()));
        requireApproval(admin);
        ObjectNode missingSource = body.deepCopy().without(List.of("expectedCode", "expectedRevision"));
        expect(409, postReq(REQUESTS, teacher, missingSource.toString()));
        expect(409, postReq(REQUESTS, teacher, body.deepCopy().put("expectedRevision", 1).toString()));
        expect(409, postReq(REQUESTS, teacher, body.deepCopy().put("expectedCode", "SC-2").toString()));
        expect(400, postReq(REQUESTS, teacher, body.deepCopy().put("reason", " ").toString()));
        String id = ok(postReq(REQUESTS, teacher, body.toString())).get("id").asText();
        ok(putReq("/api/academic/policies", admin, """
                {"termId":"testing","version":1,"requireApproval":false}
                """));
        decision(id, admin, "APPROVE", 409);
        ok(putReq("/api/academic/policies", admin, """
                {"termId":"testing","version":2,"requireApproval":true}
                """));
        jdbc.update("UPDATE campus_offering SET revision=revision+1 WHERE course_id='sc1'");
        decision(id, admin, "APPROVE", 409);
        assertThat(deskRequest(admin, id).get("status").asText()).isEqualTo("OFFICE");
        assertThat(scheduledLessons()).isEmpty();
    }

    @Test
    void weeklyExtraRejectsInvalidMinutesAndOutOfTermTailButAcceptsAll52Weeks() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        String fullYear = "[540" + ",1200".repeat(51) + "]";
        for (String starts : List.of("null", "[]", "[540]", "[545,600]", "[540,-1]", "[540,1320]",
                "[540,600.5]", "[540,null]", "[540,\"600\"]", "[540" + ",600".repeat(52) + "]")) {
            expect(400, postReq(REQUESTS, teacher, weeklyExtra(starts).toString()));
        }
        expect(400, postReq(REQUESTS, teacher, weeklyExtra("[540,600]").put("kind","MOVE").toString()));
        expect(400, postReq(REQUESTS, teacher, weeklyExtra("[540,600]").toString().replace("2030-03-01","2099-12-30")));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM academic_request WHERE course_id='sc1'", Integer.class)).isZero();
        String id = ok(postReq(REQUESTS, teacher, weeklyExtra(fullYear).toString())).get("id").asText();
        assertThat(deskRequest(admin, id).get("weeklySlots")).hasSize(52);
        decision(id, admin, "REJECT", 200);
        String retry = ok(postReq(REQUESTS, teacher, weeklyExtra(fullYear).put("retryOf", id).toString())).get("id").asText();
        assertThat(deskRequest(admin, retry).path("retryOf").asText()).isEqualTo(id);
        decision(retry, admin, "APPROVE", 200);
        LocalDate first = LocalDate.of(2030, 3, 1);
        LocalDate last = first.plusWeeks(51);
        assertThat(scheduledLessons()).hasSize(52).endsWith(last + " 20:00-22:00 rm1 CLASS");
        // Even when the integration database is H2, exercise all 52 possible MySQL start keys.
        var candidates = ApprovalArchive.approvalDayKeys(last);
        assertThat(candidates).hasSize(54).doesNotHaveDuplicates().contains("?", "D" + last)
                .doesNotContain("D" + first, "W" + first.minusWeeks(1));
        for (int i = 0; i < 52; i++) assertThat(candidates).contains("W" + first.plusWeeks(i));
        assertThat(ApprovalArchive.useLiteralDayPrefilter(List.of(Map.of("table", "r", "type", "ALL")))).isTrue();
        for (String access : List.of("range", "ref", "index")) {
            assertThat(ApprovalArchive.useLiteralDayPrefilter(List.of(
                    Map.of("table", "r", "type", access, "key", "open_key")))).isTrue();
            assertThat(ApprovalArchive.useLiteralDayPrefilter(List.of(
                    Map.of("table", "r", "type", access, "key", "idx_approval_day"),
                    Map.of("table", "p", "type", "ref", "key", "open_key")))).isFalse();
            assertThat(ApprovalArchive.useLiteralDayPrefilter(List.of(
                    Map.of("table", "r", "type", access), Map.of("table", "p", "type", "ALL")))).isFalse();
        }
        assertThat(ApprovalArchive.useLiteralDayPrefilter(List.of(
                Map.of("table", "r", "type", "ref", "key", "unknown", "possible_keys", "open_key")))).isFalse();
        assertThat(ApprovalArchive.dayRead(List.of(Map.of("table","r","key","open_key","rows",1_000L))))
                .isEqualTo(ApprovalArchive.DayRead.LITERAL_WITHOUT_OPEN_KEY);
        assertThat(ApprovalArchive.dayRead(List.of(Map.of("table","r","key","open_key","rows",999))))
                .isEqualTo(ApprovalArchive.DayRead.LITERAL);
        assertThat(ApprovalArchive.dayRead(List.of(Map.of("table","r","key","open_key"))))
                .isEqualTo(ApprovalArchive.DayRead.LITERAL);
        assertThat(ApprovalArchive.dayRead(List.of(Map.of("table","r","type","ALL","rows",50_000),
                Map.of("table","p","key","open_key","rows",50_000))))
                .isEqualTo(ApprovalArchive.DayRead.LITERAL);
        assertThat(ApprovalArchive.dayRead(List.of(Map.of("table","r","key","idx_approval_day","rows",50_000),
                Map.of("table","p","key","open_key","rows",50_000))))
                .isEqualTo(ApprovalArchive.DayRead.EXPRESSION);
        assertThat(ApprovalArchive.dayRead(List.of())).isEqualTo(ApprovalArchive.DayRead.EXPRESSION);
        String lookup = "/api/academic?approvedQuery=";
        JsonNode hit = ok(getReq(lookup + last, admin));
        assertThat(hit.at("/requests/0/request_id").asText()).isEqualTo(retry);
        assertThat(hit).isEqualTo(ok(getReq(lookup + first, admin)));
        String stored = jdbc.queryForObject("SELECT proposed_slot FROM academic_request WHERE request_id=?",
                String.class, retry);
        assertThat(stored).contains("retryOf");
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?",
                stored.replace("retryOf", "re\\u0074ryOf"), retry);
        assertThat(ok(getReq(lookup + first, admin))).isEqualTo(hit);
        assertThat(ok(getReq(lookup + last.plusWeeks(1), admin)).at("/page/total").asInt(-1)).isZero();
        jdbc.update("UPDATE academic_request SET status='WITHDRAWN' WHERE request_id=?", id);
        assertThat(ok(getReq(lookup + last, admin)).at("/page/total").asInt(-1)).isZero();
        jdbc.update("UPDATE academic_request SET status='REJECTED' WHERE request_id=?", id);
        assertThat(ok(getReq(lookup + last, admin))).isEqualTo(hit);
        for (String missing : List.of(id, retry)) {
            Integer revision = jdbc.queryForObject("SELECT session_version FROM academic_request WHERE request_id=?",
                    Integer.class, missing);
            jdbc.update("UPDATE academic_request SET session_version=NULL WHERE request_id=?", missing);
            assertThat(ok(getReq(lookup + first, admin)).at("/page/total").asInt(-1)).isZero();
            assertThat(ok(getReq(lookup + last, admin)).at("/page/total").asInt(-1)).isZero();
            jdbc.update("UPDATE academic_request SET session_version=? WHERE request_id=?", revision, missing);
            assertThat(ok(getReq(lookup + first, admin))).isEqualTo(hit);
        }
    }

    @Test
    void existingClashBlocksWeeklySubmissionAndDamagedProposalCannotBecomeOneLesson() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        ok(postReq(SESSIONS, admin, batch("CLASS", false, slot(5, 1, 8))));
        JsonNode clash = expect(409, postReq(REQUESTS, teacher, weeklyExtra("[540,600]").toString()));
        assertThat(clash.at("/conflicts/0/row").asInt()).isEqualTo(2);
        String id = ok(postReq(REQUESTS, teacher, weeklyExtra("[540,660]").toString())).get("id").asText();
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", """
                {"firstDate":"2030-03-01","roomId":"rm1","duration":120,"weeklyStarts":[540]}
                """, id);
        decision(id, admin, "APPROVE", 409);
        JsonNode review = deskRequest(admin, id);
        assertThat(review.get("status").asText()).isEqualTo("OFFICE");
        assertThat(review.has("proposed_slot")).isFalse();
        assertThat(scheduledLessons()).isEmpty();
        decision(id, teacher, "WITHDRAW", 200);
    }

    @Test
    void singleExtraRejectsInconsistentOwnershipBeforeWritingTheTimetable() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        jdbc.update("INSERT INTO campus_term VALUES ('other-term','另一学期','2024-01-01','2099-12-31')");
        ObjectNode single = weeklyExtra("[540,660]").without("weeklyStarts");
        String id = ok(postReq(REQUESTS, teacher, single.toString())).get("id").asText();
        for (String field : List.of("teacher_id", "actor_role", "session_id", "term_id")) {
            String previous = jdbc.queryForObject("SELECT " + field + " FROM academic_request WHERE request_id=?", String.class, id);
            String wrong = switch (field) {
                case "actor_role" -> "STUDENT";
                case "term_id" -> "other-term";
                default -> "other";
            };
            jdbc.update("UPDATE academic_request SET " + field + "=? WHERE request_id=?", wrong, id);
            decision(id, admin, "APPROVE", 409);
            assertThat(scheduledLessons()).isEmpty();
            assertThat(deskRequest(admin, id).path("status").asText()).isEqualTo("OFFICE");
            jdbc.update("UPDATE academic_request SET " + field + "=? WHERE request_id=?", previous, id);
        }
        decision(id, admin, "APPROVE", 200);
        assertThat(scheduledLessons()).hasSize(1);
    }

    @Test
    void unrelatedSessionCannotAppearInAnApprovedExtraSearch() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        ObjectNode single = weeklyExtra("[540,660]").without("weeklyStarts");
        String id = ok(postReq(REQUESTS, teacher, single.toString())).get("id").asText();
        decision(id, admin, "APPROVE", 200);
        String path = "/api/academic?approvedQuery=2030-03-01";
        JsonNode original = ok(getReq(path, admin));
        assertThat(original.at("/requests/0/request_id").asText()).isEqualTo(id);
        jdbc.update("UPDATE academic_request SET session_id='other' WHERE request_id=?", id);
        assertThat(ok(getReq(path, admin)).at("/page/total").asInt(-1)).isZero();
        assertThat(deskRequest(admin, id).has("approvedDates")).isFalse();
        jdbc.update("UPDATE academic_request SET session_id=NULL WHERE request_id=?", id);
        assertThat(ok(getReq(path, admin))).isEqualTo(original);
    }

    @Test
    void weeklyExtraCannotShrinkToAValidShorterBatchOrSingleAndSharesOneOpenKeyScope() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        ObjectNode three = weeklyExtra("[540,660,720]");
        ObjectNode two = weeklyExtra("[540,660]");
        ObjectNode single = three.deepCopy().without("weeklyStarts");
        String id = ok(postReq(REQUESTS, teacher, three.toString())).get("id").asText();
        for (var duplicate : List.of(two, single)) {
            assertThat(expect(409, postReq(REQUESTS, teacher, duplicate.toString())).path("error").asText())
                    .isEqualTo("ALREADY_APPLIED");
        }
        String shortened = """
                {"firstDate":"2030-03-01","roomId":"rm1","duration":120,"weeklyStarts":[540,660]}
                """;
        for (String damaged : List.of(shortened, slot(1, 1, 1))) {
            jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", damaged, id);
            decision(id, admin, "APPROVE", 409);
            var pending = deskRequest(admin, id);
            assertThat(pending.path("status").asText()).isEqualTo("OFFICE");
            assertThat(pending.path("version").asInt()).isOne();
            assertThat(pending.has("weeklySlots")).isFalse();
            assertThat(scheduledLessons()).isEmpty();
        }
        decision(id, teacher, "WITHDRAW", 200);
        String one = ok(postReq(REQUESTS, teacher, single.toString())).get("id").asText();
        expect(409, postReq(REQUESTS, teacher, three.toString()));
        jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", shortened, one);
        decision(one, admin, "APPROVE", 409);
        assertThat(scheduledLessons()).isEmpty();
    }

    @Test
    void requestIdFindsOnlyTheExactVisibleReceiptIncludingClosedRequests() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        String body = weeklyExtra("[540,660,720]").toString();
        String id = ok(postReq(REQUESTS, teacher, body)).get("id").asText();
        decision(id, teacher, "WITHDRAW", 200);
        ok(postReq(REQUESTS, teacher, body));
        String lookup = "/api/academic?requestId=";
        for (String actor : List.of(teacher, admin)) {
            var desk = ok(getReq(lookup + id + "&page=9", actor));
            assertThat(desk.at("/page/total").asInt()).isOne();
            assertThat(desk.get("requests")).hasSize(1);
            var row = desk.at("/requests/0");
            assertThat(row.path("request_id").asText()).isEqualTo(id);
            assertThat(row.path("status").asText()).isEqualTo("WITHDRAWN");
            assertThat(row.get("weeklySlots")).hasSize(3);
            assertThat(row.has("open_key")).isFalse();
            assertThat(row.has("proposed_slot")).isFalse();
        }
        for (String actor : List.of(student, teacher2Token())) {
            var hidden = ok(getReq(lookup + id, actor));
            assertThat(hidden.at("/page/total").asInt(-1)).isZero();
            assertThat(hidden.get("requests")).isEmpty();
            assertThat(hidden.has("board")).isTrue();
        }
        assertThat(ok(getReq(lookup + id.substring(0, 16), teacher)).at("/page/total").asInt(-1)).isZero();
    }

    @Test
    void legacyExtraStillReviewsAndSchedulesOnlyItsSingleSlot() throws Exception {
        String admin = login("admin01");
        jdbc.update("UPDATE campus_room SET name='2030-03-08 实验室' WHERE room_id='rm1'");
        jdbc.update("UPDATE course SET code='LAB-01' WHERE course_id='sc1'");
        String body = "{\"kind\":\"EXTRA\",\"reason\":\"补课\",\"slot\":" + slot(1, 1, 1) + "}";
        String id = ok(postReq(REQUESTS, teacher, body)).get("id").asText();
        JsonNode review = deskRequest(admin, id);
        assertThat(review.has("weeklySlots")).isFalse();
        assertThat(review.has("proposed_slot")).isFalse();
        decision(id, admin, "APPROVE", 200);
        assertThat(scheduledLessons()).containsExactly("2030-03-01 09:00-11:00 rm1 CLASS");
        JsonNode approved = deskRequest(admin, id);
        assertThat(approved.path("summary").asText()).contains("2030-03-08 实验室");
        assertThat(approved.get("approvedDates")).isEqualTo(om.valueToTree(List.of("2030-03-01")));
        assertThat(approved.path("courseName").asText()).isEqualTo("课程1");
        assertThat(approved.path("subjectCode").asText()).isEqualTo("SC-1");
        assertThat(approved.path("sectionCode").asText()).isEqualTo("LAB-01");
        assertThat(approved.has("weeklySlots")).isFalse();
        assertThat(ok(getReq("/api/academic?requestId=" + id, admin)).at("/requests/0")).isEqualTo(approved);
        assertNoApprovalSearchFields(deskRequest(teacher, id));
        String slot = slot(1, 1, 1);
        String lookup = "/api/academic?approvedQuery=";
        JsonNode hit = ok(getReq(lookup + "20300301", admin));
        assertThat(hit.at("/requests/0/request_id").asText()).isEqualTo(id);
        assertThat(ok(getReq(lookup + "20300308", admin)).at("/page/total").asInt(-1)).isZero();
        // The identical JSON is valid for sc1 only. Reusing a decode must not transfer approval
        // across courses or expose a malformed record, even within the same read batch.
        jdbc.update("""
                INSERT INTO academic_request(request_id,kind,actor_id,actor_role,actor_name,term_id,course_id,
                        teacher_id,proposed_slot,summary,reason,status,version,submitted_at)
                SELECT ?,kind,actor_id,actor_role,actor_name,term_id,'sc2',teacher_id,proposed_slot,
                       summary,reason,status,version,submitted_at FROM academic_request WHERE request_id=?
                """, "0".repeat(32), id);
        assertThat(ok(getReq(lookup + "20300301", admin))).isEqualTo(hit);
        assertThat(ok(getReq(lookup + "sc1", admin))).isEqualTo(hit);
        assertThat(ok(getReq(lookup + "sc2", admin)).at("/page/total").asInt(-1)).isZero();
        // A date in the stored room ID can only add a candidate. A legacy single slot needs no parent revision.
        JsonNode noHit = ok(getReq(lookup + "20300308", admin));
        jdbc.update("UPDATE academic_request SET proposed_slot=?,session_version=NULL WHERE request_id=?",
                slot.replace("rm1", "2030-03-08"), id);
        assertThat(ok(getReq(lookup + "20300308", admin))).isEqualTo(noHit);
        assertThat(ok(getReq(lookup + "20300301", admin))).isEqualTo(hit);
        // Escaped and legacy timestamp dates still denote the same approved day.
        for (String value : List.of("2030-03-0\\u0031", "2030-03-01T00:00:00")) {
            jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", slot.replace("2030-03-01", value), id);
            assertThat(ok(getReq(lookup + "2030-03-01", admin))).isEqualTo(hit);
        }
        for (String damaged : new String[] {null, "{}", slot.replace("2030-03-01", ""),
                slot.replace("09:00", "09:60"), slot.replace("11:00", "24:00"),
                slot.replace("09:00", "09:00:01"), slot.replace("11:00", "11:00:00.000001"),
                slot.replace("09:00", "09x00"), slot.replace("2030-03-01", "2030-02-29"),
                slot.replace("2030-03-01", "2030-03-32"), slot.replace("rm1", " "),
                slot + " {}", slot.replace("09:00", "11:00"),
                slot.substring(0, slot.length()-1), slot.replace("\"date\":", "\"date\":\"2030-03-08\",\"date\":"),
                slot.replace("11:00", "08:00"), slot.replace("sc1", "sc2")}) {
            jdbc.update("UPDATE academic_request SET proposed_slot=? WHERE request_id=?", damaged, id);
            assertThat(deskRequest(admin, id).has("approvedDates")).isFalse();
            assertThat(ok(getReq(lookup + "20300301", admin)).at("/page/total").asInt(-1)).isZero();
            assertThat(ok(getReq(lookup + "20300308", admin))).isEqualTo(noHit);
        }
    }

    @Test
    void weeklyDraftIsNotAnApprovalAndIsRecheckedAfterPreview() throws Exception {
        String admin = login("admin01");
        requireApproval(admin);
        int revision = jdbc.queryForObject("SELECT revision FROM campus_offering WHERE course_id='sc1'", Integer.class);
        String rows = batch("CLASS", true, slot(1,1,1), slot(1,1,8));
        String text = rows.replaceFirst("\\{", "{\"handoff\":{\"courseId\":\"sc1\",\"revision\":" + revision + "},");
        String commit = text.replace("\"preview\":true", "\"preview\":false");
        assertThat(ok(postReq(SESSIONS, teacher, text)).get("approvalRows")).isEqualTo(om.readTree("[1,2]"));
        assertThat(expect(409, postReq(SESSIONS, teacher, commit)).path("error").asText()).isEqualTo("APPROVAL_REQUIRED");
        expect(403, postReq(SESSIONS, student, text));
        expect(403, postReq(SESSIONS, teacher2Token(), text));
        expect(400, postReq(SESSIONS, admin, text.replace("2030-03-08","2030-03-09")));
        expect(400, postReq(SESSIONS, admin, text.replace(slot(1,1,8),slot(2,1,8))));
        expect(400, postReq(SESSIONS, admin, text.replaceFirst("11:00","11:15")));
        expect(400, postReq(SESSIONS, admin, text.replace("CLASS","EXAM")));
        assertThat(ok(postReq(SESSIONS, admin, text)).get("conflicts")).isEmpty();
        jdbc.update("UPDATE campus_offering SET revision=revision+1 WHERE course_id='sc1'");
        for (String stale : List.of(text, commit)) {
            assertThat(expect(409, postReq(SESSIONS, admin, stale)).path("error").asText()).isEqualTo("HANDOFF_STALE");
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'", Integer.class)).isZero();
        String fresh = commit.replace("\"revision\":" + revision, "\"revision\":" + (revision + 1));
        assertThat(ok(postReq(SESSIONS, admin, fresh)).get("saved")).hasSize(2);
        expect(409, postReq(SESSIONS, admin, fresh));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'", Integer.class)).isEqualTo(2);
    }

    @Test
    void approvalSearchValidatesKindAndCannotOverrideStoredLessons() throws Exception {
        String path = BASE + "/suggestions";
        String id = create(1, 1);
        requireApproval(login("admin01"));
        String target = slot(1, 1, 2);
        String query = "{\"slot\":" + target + ",\"weeks\":1}";
        String move = moveSearch(id, target);
        for (String kind : List.of("", " ", "exam", "OTHER")) {
            expect(400, postReq(path, teacher, withKind(query, kind)));
            expect(400, postReq(path, teacher, withKind(move, kind)));
        }
        assertThat(ok(postReq(path, teacher, withKind(query, "CLASS"))).path("approvalRequired"))
                .isEqualTo(BooleanNode.TRUE);
        assertThat(ok(postReq(path, teacher, withKind(query, "EXAM"))).path("approvalRequired"))
                .isEqualTo(BooleanNode.FALSE);
        assertThat(ok(postReq(path, teacher, withKind(move, "EXAM"))).path("approvalRequired"))
                .isEqualTo(BooleanNode.TRUE);
        assertThat(expect(409, postReq(SESSIONS, teacher, batch("CLASS", false, target))).path("error").asText())
                .isEqualTo("APPROVAL_REQUIRED");
    }

    @Test
    void timetableAndSuggestionsReturnTheServerClockUsedByRequests() throws Exception {
        var before = Times.now().withNano(0);
        JsonNode board = ok(getReq(BASE, teacher));
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher, "{\"slot\":" + slot(1, 1, 2) + ",\"weeks\":1}"));
        var after = Times.now();
        for (JsonNode response : List.of(board, plan)) {
            LocalDate date = LocalDate.parse(response.path("today").asText());
            LocalTime time = LocalTime.parse(response.path("localTime").asText());
            assertThat(date.atTime(time)).isBetween(before, after);
        }
    }

    @Test
    void approvalHintsForNewAndMovedLessonsDependOnTheActor() throws Exception {
        String path = BASE + "/suggestions";
        String admin = login("admin01");
        String target = slot(1, 1, 2);
        String search = "{\"slot\":" + target + ",\"weeks\":2}";
        assertThat(ok(postReq(path, teacher, search)).path("approvalRequired")).isEqualTo(BooleanNode.FALSE);
        String id = create(1, 1);
        String move = "{\"slot\":" + target + ",\"version\":1}";
        requireApproval(admin);

        for (String query : List.of(search, moveSearch(id, target))) {
            JsonNode plan = ok(postReq(path, teacher, query));
            assertThat(plan.path("approvalRequired")).isEqualTo(BooleanNode.TRUE);
            assertThat(plan.at("/choices/0/shiftMinutes").asInt(-1)).isZero();
            assertThat(ok(postReq(path, admin, query)).path("approvalRequired")).isEqualTo(BooleanNode.FALSE);
        }
        assertThat(expect(409, putReq(SESSIONS + "/" + id, teacher, move)).path("error").asText())
                .isEqualTo("APPROVAL_REQUIRED");
        ok(putReq(SESSIONS + "/" + id, admin, move));
        String extra = slot(1, 1, 3);
        assertThat(ok(postReq(SESSIONS, admin, batch("CLASS", true, extra))).get("approvalRows"))
                .isEqualTo(om.createArrayNode());
        assertThat(ok(postReq(SESSIONS, admin, batch("CLASS", false, extra))).get("saved")).hasSize(1);
    }

    @Test
    void approvalPolicyDoesNotRestrictExamCreationOrRescheduling() throws Exception {
        requireApproval(login("admin01"));
        String exam = slot(1, 1, 1);
        assertThat(ok(postReq(SESSIONS, teacher, batch("EXAM", true, exam))).get("approvalRows"))
                .isEqualTo(om.createArrayNode());
        String id = ok(postReq(SESSIONS, teacher, batch("EXAM", false, exam))).at("/saved/0").asText();
        String target = slot(1, 1, 2);
        assertThat(ok(postReq(BASE + "/suggestions", teacher, moveSearch(id, target))).path("approvalRequired"))
                .isEqualTo(BooleanNode.FALSE);
        assertThat(ok(postReq(BASE + "/suggestions", teacher, withKind(moveSearch(id, target), "CLASS")))
                .path("approvalRequired")).isEqualTo(BooleanNode.FALSE);
        ok(putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + target + ",\"version\":1}"));
    }

    @Test
    void approvalIsRecheckedForTheWholeBatchAndReportedAlongsideConflicts() throws Exception {
        String admin = login("admin01");
        jdbc.update("INSERT INTO campus_term VALUES ('other','另一学期','2030-01-01','2030-12-31')");
        jdbc.update("UPDATE campus_offering SET term_id='other',subject_code='SC-1' WHERE course_id='sc3'");
        String[] rows = {slot(3, 1, 1), slot(1, 1, 2), slot(2, 1, 3), slot(1, 1, 9)};
        JsonNode initial = ok(postReq(SESSIONS, teacher, batch("CLASS", true, rows)));
        assertThat(initial.get("approvalRows")).isEqualTo(om.createArrayNode());
        assertThat(initial.get("conflicts")).isEmpty();
        requireApproval(admin);
        assertThat(expect(409, postReq(SESSIONS, teacher, batch("CLASS", false, rows))).path("error").asText())
                .isEqualTo("APPROVAL_REQUIRED");
        rows[3] = rows[1];
        JsonNode preview = ok(postReq(SESSIONS, teacher, batch("CLASS", true, rows)));
        assertThat(preview.path("approvalRows")).isEqualTo(om.readTree("[2,3,4]"));
        assertThat(preview.at("/conflicts/0/row").asInt()).isEqualTo(4);
        assertThat(preview.get("saved")).isEmpty();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id LIKE 'sc%'", Integer.class))
                .isZero();
    }

    @Test
    void approvalPolicyNeverGrantsAccessToOtherTeachersOrStudents() throws Exception {
        String id = create(1, 1);
        requireApproval(login("admin01"));
        String target = slot(1, 1, 2);
        String query = "{\"slot\":" + target + ",\"weeks\":1}";
        String move = moveSearch(id, target);
        String sessions = "SELECT * FROM campus_session ORDER BY session_id";
        String requests = "SELECT * FROM academic_request ORDER BY request_id";
        var original = jdbc.queryForList(sessions);
        var pending = jdbc.queryForList(requests);
        for (String actor : List.of(teacher2Token(), student)) {
            for (String body : List.of(query, move, withKind(query, "EXAM"), withKind(move, "EXAM"))) {
                expect(403, postReq(BASE + "/suggestions", actor, body));
                assertThat(jdbc.queryForList(sessions)).isEqualTo(original);
                assertThat(jdbc.queryForList(requests)).isEqualTo(pending);
            }
            for (boolean preview : List.of(true, false)) {
                expect(403, postReq(SESSIONS, actor, batch("CLASS", preview, slot(5, 1, 3), target)));
                assertThat(jdbc.queryForList(sessions)).isEqualTo(original);
                assertThat(jdbc.queryForList(requests)).isEqualTo(pending);
            }
        }
    }

    @Test
    void alternativesKeepNearestAndSpreadAcrossTheWholeWindow() throws Exception {
        String original = slot(1,1,1).replace("11:00","10:30");
        String second = original.replace("03-01","03-08");
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, second)));
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher,
                "{\"slot\":" + original + ",\"weeks\":2}"));
        assertThat(plan.path("availableStarts").asInt()).isEqualTo(14);
        assertThat(plan.at("/conflictWeeks/0").asInt()).isEqualTo(2);
        assertThat(plan.at("/choices/2/shiftMinutes").asInt()).isEqualTo(105);
        assertThat(plan.at("/spread/0")).isEqualTo(plan.at("/choices/0"));
        assertThat(plan.at("/spread/1/shiftMinutes").asInt()).isEqualTo(-90);
        assertThat(plan.at("/spread/2/shiftMinutes").asInt()).isEqualTo(180);
        assertThat(plan.path("sameRoom")).isEqualTo(plan.path("choices"));
        assertThat(plan.path("roomTooSmall").asBoolean()).isFalse();
    }

    @Test
    void minuteFallbackKeepsBothEquidistantStartsForConsecutiveWeeks() throws Exception {
        String room = slot(3, 1, 3);
        ok(postReq(SESSIONS, teacher, batch("CLASS", false,
                room.replace("09:00", "05:00").replace("11:00", "07:58"),
                room.replace("09:00", "08:58").replace("11:00", "10:02"),
                room.replace("11:00", "17:00").replace("09:00", "11:02"))));
        String query = "{\"slot\":" + slot(1,1,3).replace("11:00","10:00") + ",\"weeks\":2}";
        JsonNode starts = ok(postReq(BASE + "/suggestions", teacher, query)).path("minuteFallback");
        assertThat(starts.size()).isEqualTo(2);
        assertThat(starts.at("/0/start").asText()).startsWith("10:02");
        assertThat(starts.at("/1/start").asText()).startsWith("07:58");
        assertThat(starts.at("/0/week").asInt()).isEqualTo(1);
        assertThat(starts.at("/1/week").asInt()).isEqualTo(1);
    }

    @Test
    void minuteFallbackRequiresAFullDurationWithinTheOriginalRoomAndRadius() throws Exception {
        String[] left = {"10:02", "10:03", "10:00", "12:14"};
        String[] right = {"11:02", "11:02", "11:00", "13:14"};
        for (int i = 0; i < left.length; i++) {
            String lesson = slot(3, 1, 1 + 7 * i);
            ok(postReq(SESSIONS, teacher, batch("CLASS", false,
                    lesson.replace("09:00","05:00").replace("11:00",left[i]),
                    lesson.replace("11:00","17:00").replace("09:00",right[i]))));
        }
        String query = "{\"slot\":" + slot(1,1,1).replace("11:00","10:00") + ",\"weeks\":4}";
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher, query));
        assertThat(plan.path("roomTimeline").size()).isEqualTo(25);
        assertThat(plan.path("minuteFallback").size()).isEqualTo(1);
        JsonNode exact = plan.at("/minuteFallback/0");
        assertThat(exact.path("week").asInt()).isEqualTo(1);
        assertThat(exact.path("start").asText()).startsWith("10:02");
        assertThat(exact.path("end").asText()).startsWith("11:02");
        assertThat(exact.size()).isEqualTo(3);
    }

    @Test
    void originalRoomTimelineListsEachBlockedWeekOnceAndAllowsTouchingIntervals() throws Exception {
        // Another teacher's exam blocks only the room in week 1. In week 2 the instructor
        // is busy in a different room and the requested room is occupied as well.
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5,1,1), slot(5,1,8))));
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, slot(3,2,8))));
        String query = "{\"slot\":" + slot(3,1,1) + ",\"weeks\":3}";
        JsonNode plan = ok(postReq(BASE + "/suggestions", teacher, query));
        JsonNode rows = plan.path("roomTimeline");
        assertThat(rows.size()).isEqualTo(25);
        assertThat(rows.at("/4/start").asText()).startsWith("07:00");
        assertThat(rows.at("/4/end").asText()).startsWith("09:00");
        assertThat(rows.get(4).get("conflictWeeks")).isEmpty();
        assertThat(rows.at("/5/conflictWeeks").toString()).isEqualTo("[1,2]");
        assertThat(rows.get(12).get("conflictWeeks")).isEqualTo(plan.get("conflictWeeks"));
        assertThat(rows.at("/19/conflictWeeks").toString()).isEqualTo("[1,2]");
        assertThat(rows.get(20).get("conflictWeeks")).isEmpty();
        assertThat(rows.toString()).doesNotContain("SC-5", "stu_", "teacher", "sessionId");
    }

    @Test
    void suggestionsCoverEveryWeekAndSaveRechecksNewBookings() throws Exception {
        String path = BASE + "/suggestions";
        String request = "{\"slot\":" + slot(1, 2, 1) + ",\"weeks\":2}";
        // A different teacher's exam overlaps only the second week for a shared student.
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5, 2, 8))));
        expect(403, postReq(path, student, request));
        expect(403, postReq(path, teacher2Token(), request));
        expect(400, postReq(path, teacher, request.replace("\"weeks\":2", "\"weeks\":53")));
        JsonNode result = ok(postReq(path, teacher, request));
        assertThat(result.get("sameRoom")).isEmpty();
        assertThat(result.get("roomTimeline")).isEmpty();
        assertThat(result.get("minuteFallback")).isEmpty();
        assertThat(result.path("roomTooSmall").asBoolean()).isTrue();
        assertThat(result.at("/choices/0/roomId").asText()).isEqualTo("rm1");
        assertThat(result.at("/choices/0/start").asText()).startsWith("11:00");
        assertThat(result.at("/choices/0/end").asText()).startsWith("13:00");
        assertThat(result.at("/choices/0/shiftMinutes").asInt()).isEqualTo(120);
        assertThat(result.at("/choices/1/start").asText()).startsWith("07:00");
        String first = slot(1,1,1).replace("11:00","13:00").replace("09:00","11:00");
        String second = first.replace("03-01","03-08");
        assertThat(ok(postReq(SESSIONS, teacher, batch("CLASS",true,first,second)))
                .get("conflicts").size()).isZero();
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, second)));
        expect(409, postReq(SESSIONS, teacher, batch("CLASS",false,first,second)));
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'",
                Integer.class)).isEqualTo(1);
    }

    @Test
    void roomOnlyConflictCanKeepTimeButFullDayBlockReturnsNoChoice() throws Exception {
        String path = BASE + "/suggestions";
        String request = "{\"slot\":" + slot(3,1,1) + ",\"weeks\":2}";
        ok(postReq(SESSIONS, teacher2Token(), batch("EXAM", false, slot(5,1,8))));
        JsonNode plan = ok(postReq(path, teacher, request));
        JsonNode first = plan.at("/choices/0");
        assertThat(plan.at("/sameRoom/0/roomId").asText()).isEqualTo("rm1");
        assertThat(plan.at("/sameRoom/0/shiftMinutes").asInt()).isEqualTo(120);
        assertThat(plan.path("conflictWeeks").size()).isOne();
        assertThat(first.path("roomId").asText()).isEqualTo("rm2");
        assertThat(first.path("shiftMinutes").asInt(-1)).isZero();
        String wholeDay = slot(2,2,1).replace("09:00","00:00").replace("11:00","23:59");
        ok(postReq(SESSIONS, teacher, batch("CLASS", false, wholeDay)));
        JsonNode blocked = ok(postReq(path, teacher, request));
        for (String mode : List.of("choices", "sameRoom", "spread")) assertThat(blocked.get(mode)).isEmpty();
        assertThat(ok(postReq(path, teacher, request.replace("2030-03-01","2099-12-20")
                .replace("09:00","00:00").replace("11:00","00:45"))).get("choices").size()).isEqualTo(3);
        expect(400, postReq(path, teacher, request.replace("2030-03-01","2099-12-31")));
    }

    @Test
    void suggestionsRespectFrozenSessionsVersionsAndBoundaries() throws Exception {
        String path = BASE + "/suggestions";
        String id = create(1,1);
        String request = "{\"slot\":" + slot(1,1,1) + ",\"sessionId\":\"" + id + "\",\"version\":1,\"weeks\":1}";
        assertThat(ok(postReq(path, teacher, request)).at("/choices/0/shiftMinutes").asInt(-1)).isZero();
        expect(409, postReq(path, teacher, request.replace("\"version\":1", "\"version\":2")));
        expect(400, postReq(path, teacher, request.replace("2030-03-01","2100-01-01")));
        expect(400, postReq(path, teacher, request.replace("09:00","11:00")));
        expect(400, postReq(path, teacher, request.replace("\"weeks\":1", "\"weeks\":2")));
        ok(postReq(BASE + "/attendance/" + id, student, action("LEAVE","stu_0101","","请假测试",1)));
        expect(409, postReq(path, teacher, request));
    }

    @Test
    void attendanceKeepsUnmarkedAndLeaveDistinctAndRemembersMakeup() throws Exception {
        String id = create(1,1);
        String path = BASE + "/attendance/" + id;
        assertThat(ok(getReq(path, student)).get("students").size()).isEqualTo(1);
        expect(403, getReq(path, teacher2Token()));
        expect(403, getReq(path, login("s2026010103")));
        String leave = action("LEAVE", "stu_0101", "", "参加技能竞赛", 1);
        expect(403, postReq(path, student, leave.replace("0101", "0102")));
        assertThat(ok(postReq(path, student, leave)).at("/students/0/leaveStatus").asText()).isEqualTo("PENDING");
        String approve = action("APPROVE", "stu_0101", "", "", 2);
        expect(403, postReq(path, student, approve));
        JsonNode roster = ok(postReq(path, teacher, approve));
        assertThat(roster.at("/students/0/mark").asText()).isEqualTo("LEAVE");
        assertThat(roster.at("/students/1/mark").asText()).isEqualTo("UNMARKED");
        expect(409, postReq(path, teacher, approve));
        expect(409, postReq(path, teacher, action("MARK","stu_0101","ABSENT","",3)));
        ok(postReq(path, teacher, action("MARK","stu_0102","ABSENT","",1)));
        expect(400, postReq(path, teacher, action("MARK","stu_0102","PRESENT","",2)));
        roster = ok(postReq(path, teacher, action("MARK","stu_0102","PRESENT","现场签到单",2)));
        assertThat(roster.at("/changes/0/oldMark").asText()).isEqualTo("ABSENT");
        assertThat(roster.at("/changes/0/reason").asText()).isEqualTo("现场签到单");
        assertThat(ok(getReq(path, student)).get("changes").size()).isZero();
        ok(deleteReq("/api/teacher/courses/sc1/members/stu_0102", teacher));
        ok(postReq("/api/teacher/courses/sc1/members", teacher, "{\"studentId\":\"stu_0103\"}"));
        JsonNode frozen = ok(getReq(path, teacher)).get("students");
        assertThat(frozen.size()).isEqualTo(2);
        assertThat(frozen.at("/1/studentId").asText()).isEqualTo("stu_0102");
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1,1,2) + ",\"version\":1}"));
    }

    private String action(String type, String id, String mark, String reason, int version) throws Exception {
        return om.writeValueAsString(Map.of("action", type, "studentId", id, "mark", mark, "reason", reason,
                "version", version, "sessionVersion", 1));
    }

    @Test
    void departureArchivesPendingLeaveBeforePromotionAndReleasesLessonForMoving() throws Exception {
        String other = login("s2026010102");
        String id = create(4, 2);
        String path = BASE + "/attendance/" + id;
        ok(postReq(ENROLL + "sc4", student, "{}"));
        ok(postReq(ENROLL + "sc4", other, "{}"));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "参加技能竞赛", 1)));
        String move = "{\"slot\":" + slot(4, 1, 3) + ",\"version\":1}";
        expect(409, putReq(SESSIONS + "/" + id, teacher, move));
        ok(deleteReq(ENROLL + "sc4", student));
        expect(403, getReq(path, student));
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("students")).hasSize(1);
        assertThat(roster.at("/students/0/studentId").asText()).isEqualTo("stu_0102");
        var cancelled = roster.at("/cancelledLeaves/0");
        assertThat(cancelled.path("status").asText()).isEqualTo("PENDING");
        assertThat(cancelled.path("cancelledBy").asText()).isEqualTo("stu_0101");
        assertThat(cancelled.path("reason").asText()).isEqualTo("参加技能竞赛");
        assertThat(ok(getReq(path, other)).path("cancelledLeaves")).isEmpty();
        var session = ok(getReq(BASE, teacher)).path("sessions").findParents("sessionId").stream()
                .filter(s -> id.equals(s.path("sessionId").asText())).findFirst().orElseThrow();
        assertThat(session.path("pending").asInt(-1)).isZero();
        assertThat(session.path("hasLeave").asBoolean(true)).isFalse();
        expect(404, postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 2)));
        ok(putReq(SESSIONS + "/" + id, teacher, move));
        assertThat(ok(getReq(path, teacher)).at("/cancelledLeaves/0/date").asText()).isEqualTo("2030-03-02");
    }

    @Test
    void rejoiningCannotReviveCancelledLeaveOrAcceptStaleActions() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        String original = action("LEAVE", "stu_0101", "", "首次申请", 1);
        String approve = action("APPROVE", "stu_0101", "", "", 2);
        ok(postReq(path, student, original));
        ok(postReq(path, teacher, approve));
        ok(deleteReq("/api/teacher/courses/sc1/members/stu_0101", teacher));
        assertThat(ok(getReq(path, teacher)).at("/cancelledLeaves/0/reviewedBy").asText()).isEqualTo("t_01");
        ok(postReq(ENROLL + "sc1", student, "{}"));
        var own = ok(getReq(path, student));
        assertThat(own.at("/students/0/mark").asText()).isEqualTo("UNMARKED");
        assertThat(own.at("/students/0/version").asInt()).isEqualTo(4);
        assertThat(own.at("/cancelledLeaves/0/status").asText()).isEqualTo("APPROVED");
        assertThat(own.toString()).doesNotContain("t_01");
        expect(409, postReq(path, student, original));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "第二次申请", 4)));
        expect(409, postReq(path, teacher, approve));
        ok(postReq(path, teacher, action("REJECT", "stu_0101", "", "", 5)));
        ok(deleteReq(ENROLL + currentRoster("sc1", student), student));
        assertThat(ok(getReq(path, teacher)).path("cancelledLeaves")).hasSize(2);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_notice WHERE tab_name='attendance' AND recipient='t_01'",
                Integer.class)).isEqualTo(2);
        ok(putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 3) + ",\"version\":1}"));
    }

    @Test
    void frozenLeaveRemainsOnRollAndFailedWithdrawalLeavesLiveRequestUntouched() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "比赛", 1)));
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE course_id='sc1'");
        expect(409, deleteReq(ENROLL + "sc1", student));
        jdbc.update("UPDATE scoresheet SET status='DRAFT' WHERE course_id='sc1'");
        ok(postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 2)));
        ok(postReq(path, teacher, action("MARK", "stu_0102", "PRESENT", "", 1)));
        ok(deleteReq(ENROLL + "sc1", student));
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("students")).hasSize(2);
        assertThat(roster.at("/students/0/mark").asText()).isEqualTo("LEAVE");
        assertThat(roster.path("cancelledLeaves")).isEmpty();
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 2) + ",\"version\":1}"));
    }

    @Test
    void repeatedReentryPreservesLaterRollVersionAndOtherStudentsLiveLeave() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        String other = login("s2026010102");
        ok(postReq(path, other, action("LEAVE", "stu_0102", "", "保留申请", 1)));
        for (int version : List.of(1, 3, 5)) {
            ok(postReq(path, student, action("LEAVE", "stu_0101", "", "申请" + version, version)));
            ok(deleteReq(ENROLL + currentRoster("sc1", student), student));
            ok(postReq(ENROLL + "sc1", student, "{}"));
            expect(409, postReq(path, teacher, action("REJECT", "stu_0101", "", "", version + 1)));
        }
        var roster = ok(getReq(path, teacher));
        assertThat(roster.path("cancelledLeaves")).hasSize(3);
        assertThat(roster.at("/students/0/version").asInt()).isEqualTo(7);
        assertThat(roster.at("/students/1/leaveStatus").asText()).isEqualTo("PENDING");
        assertThat(ok(getReq(path, other)).path("cancelledLeaves")).isEmpty();
        expect(409, putReq(SESSIONS + "/" + id, teacher, "{\"slot\":" + slot(1, 1, 3) + ",\"version\":1}"));
        var frozen = ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 7)));
        assertThat(frozen.at("/students/0/version").asInt()).isEqualTo(8);
        ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "现场记录", 8)));
        assertThat(ok(getReq(path, student)).path("changes")).hasSize(1);
    }

    @Test
    void catalogPagesVisibleSectionsAndLoadsOnlyRequestedPublicTimes() throws Exception {
        String catalog = BASE + "/enroll?termId=testing&size=2";
        create(3, 1);
        create(3, 2);
        var first = ok(getReq(catalog, student));
        assertThat(first.path("total").asInt()).isEqualTo(5);
        assertThat(first.path("courses")).hasSize(2);
        assertThat(first.has("rooms") || first.has("sessions")).isFalse();
        var second = ok(getReq(catalog + "&page=2", student));
        assertThat(second.at("/courses/0/courseId").asText()).isEqualTo("sc3");
        assertThat(second.at("/courses/0/sessionCount").asInt()).isEqualTo(2);
        assertThat(ok(getReq(catalog + "&page=200", student)).path("page").asInt()).isEqualTo(3);
        assertThat(ok(getReq(catalog + "&q=sc-3", student)).path("total").asInt()).isOne();
        assertThat(ok(getReq(catalog + "&q=none", student)).path("courses")).isEmpty();
        assertThat(ok(getReq(catalog, teacher)).path("total").asInt()).isEqualTo(4);
        assertThat(ok(getReq(catalog, login("admin01"))).path("total").asInt()).isEqualTo(5);
        expect(400, getReq(catalog + "&page=0", student));
        expect(400, getReq(BASE + "/enroll?size=101", student));
        String path = ENROLL + "sc3/sessions";
        var times = ok(getReq(path, student));
        assertThat(times).hasSize(2);
        assertThat(times.at("/1/date").asText()).isEqualTo("2030-03-02");
        assertThat(times.toString()).doesNotContain("pending", "rollTaken", "studentId", "leaveReason");
        expect(403, getReq(path, teacher2Token()));
        expect(404, getReq(ENROLL + "missing/sessions", student));
    }

    @Test
    void batchReportsBothSidesAndOnlyMovesOneOccurrence() throws Exception {
        String first = create(1,1);
        String second = create(1,8);
        expect(403, postReq(SESSIONS, student, batch("EXAM",false,slot(1,1,2))));
        expect(403, postReq(SESSIONS, teacher, batch("EXAM",true,slot(5,1,2))));
        String other = teacher2Token();
        assertThat(ok(getReq(BASE, other)).toString()).doesNotContain(first);
        String preview = batch("EXAM",true,slot(1,2,1),slot(2,1,1),slot(2,1,1));
        JsonNode clashes = ok(postReq(SESSIONS, teacher, preview)).get("conflicts");
        assertThat(clashes.toString()).contains("教室容量不足", "教师时间冲突", "同一教学班", "同一教室",
                "名学生时间冲突", "第 3 行", "第 2 行", "SC-1");
        expect(409, postReq(SESSIONS, teacher, preview.replace("true", "false")));
        String restricted = expect(409, postReq(SESSIONS, other, batch("CLASS",false,slot(5,2,1)))).toString();
        assertThat(restricted).contains("名学生时间冲突").doesNotContain("SC-1", "张伟");
        String change = "{\"slot\":" + slot(1,1,2) + ",\"version\":1}";
        expect(403, putReq(SESSIONS + "/" + first, other, change));
        ok(putReq(SESSIONS + "/" + first, teacher, change));
        expect(409, putReq(SESSIONS + "/" + first, teacher, change));
        assertThat(jdbc.queryForObject("SELECT session_date FROM campus_session WHERE session_id=?",String.class,second))
                .isEqualTo("2030-03-08");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id LIKE 'sc%'", Integer.class)).isEqualTo(2);
    }

    @Test
    void duplicateApplicationKeepsPositionAndTeacherCannotOverfillOrJumpQueue() throws Exception {
        String second = login("s2026010102");
        String third = login("s2026010103");
        String path = ENROLL + "sc4";
        expect(403, postReq(path, teacher,"{}"));
        assertThat(ok(postReq(path,student,"{}")).get("status").asText()).isEqualTo("ENROLLED");
        ok(postReq(path,student,"{}"));
        ok(postReq(path,second,"{}"));
        ok(postReq(path,third,"{}"));
        ok(postReq(path,second,"{}"));
        assertThat(ok(getReq(BASE + "/enroll",second)).toString()).contains("\"position\":1");
        expect(409, postReq(MEMBERS, teacher, "{\"studentId\":\"stu_0104\"}"));
        expect(409, postReq(MEMBERS + "/bulk",teacher,"{\"classId\":\"cls_02\",\"dryRun\":true}"));
        ok(deleteReq(path,student));
        assertThat(enrolled()).isEqualTo("stu_0102");
        expect(409, deleteReq(BASE + "/waitlist/sc4",second));
        ok(deleteReq(MEMBERS + "/stu_0102",teacher));
        assertThat(enrolled()).isEqualTo("stu_0103");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='sc4'",Integer.class)).isZero();
    }

    @Test
    void promotionRechecksCrossCourseTimingAndSkipsConflicts() throws Exception {
        String path = ENROLL + "sc4";
        ok(postReq(path,login("s2026010103"),"{}"));
        ok(postReq(path,student,"{}"));
        ok(postReq(path,login("s2026010104"),"{}"));
        create(4,1);
        ok(postReq(SESSIONS, teacher2Token(),batch("EXAM",false,slot(5,2,1))));
        ok(deleteReq(MEMBERS + "/stu_0103",teacher));
        assertThat(enrolled()).isEqualTo("stu_0104");
        assertThat(ok(getReq(BASE + "/enroll",student)).toString()).contains("考试时间冲突");
        expect(409,postReq(path,student,"{}"));
    }

    @Test
    void adminCanMoveToALargerRoomAndRestoreSeatsWhileStudentsCanCancelWaiting() throws Exception {
        String admin = login("admin01");
        String id = ok(postReq(SESSIONS,admin,batch("EXAM",false,slot(3,2,4)))).at("/saved/0").asText();
        String path = ENROLL+"sc3";
        String second = login("s2026010102");
        String third = login("s2026010103");
        ok(postReq(path,student,"{}"));
        assertThat(ok(postReq(path,second,"{}")).get("status").asText()).isEqualTo("WAITING");
        ok(postReq(path,third,"{}"));
        ok(deleteReq(BASE+"/waitlist/sc3",third));
        expect(403,postReq(BASE+"/waitlist/sc3",third,"{}"));
        ok(putReq(SESSIONS+"/"+id,admin,"{\"slot\":"+slot(3,1,4)+",\"version\":1}"));
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id='sc3'",String.class))
                .containsExactlyInAnyOrder("stu_0101","stu_0102");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_waitlist WHERE course_id='sc3'",Integer.class))
                .isZero();
        expect(400,postReq(SESSIONS,admin,batch("EXAM",false,slot(3,1,3).replace("2030","2100"))));
        expect(403,postReq(BASE+"/rooms",student,"{\"name\":\"图书馆\",\"capacity\":22}"));
    }

    @Test
    void partialPracticeMarksSurviveAttemptedWithdrawal() throws Exception {
        jdbc.update("""
                INSERT INTO result_component(scoresheet_id,student_id,exam_state,practice_score)
                SELECT scoresheet_id,'stu_0101','REGULAR',0 FROM scoresheet WHERE course_id='sc1'
                """);
        assertThat(expect(409,deleteReq(ENROLL+"sc1",student)).get("error").asText()).isEqualTo("HAS_COMPONENTS");
        assertThat(expect(409, deleteReq("/api/teacher/courses/sc1/members/stu_0101", teacher))
                .get("error").asText()).isEqualTo("HAS_COMPONENTS");
        assertThat(ok(getReq("/api/teacher/courses/sc1/members", teacher))
                .at("/members/0/hasComponents").asBoolean()).isTrue();
        assertThat(jdbc.queryForObject("""
                SELECT COUNT(*) FROM result_component g JOIN scoresheet s ON s.scoresheet_id=g.scoresheet_id
                WHERE s.course_id='sc1' AND g.practice_score=0
                """,Integer.class)).isOne();
    }

    @Test
    void cannotSelfEnrollInLockedGroupOrWithdrawPublishedOrDraftMarks() throws Exception {
        jdbc.update("UPDATE scoresheet SET status='CONFIRMED' WHERE course_id='sc1'");
        expect(409,postReq(ENROLL+"sc1",login("s2026010103"),"{}"));
        expect(409,deleteReq(ENROLL+"sc1",student));
        jdbc.update("""
                INSERT INTO score SELECT scoresheet_id,'stu_0101',0,CURRENT_TIMESTAMP FROM scoresheet
                WHERE course_id='sc2'
                """);
        var rejected = expect(409,deleteReq(ENROLL+"sc2",student));
        assertThat(rejected.get("error").asText()).isEqualTo("HAS_DRAFT_SCORE");
        assertThat(rejected.has("existingScore")).isFalse();
        expect(404,postReq(ENROLL+"unknown",student,"{}"));
    }

    @Test
    void roomNamesAreTrimmedAndCapacitiesAreBounded() throws Exception {
        String path = BASE + "/rooms";
        for (String body : List.of("{}", "{\"name\":\" \"}", "{\"name\":\"大厅\"}",
                "{\"name\":\"大厅\",\"capacity\":0}", "{\"name\":\"大厅\",\"capacity\":100001}",
                om.writeValueAsString(Map.of("name", "甲".repeat(101), "capacity", 1)))) {
            assertThat(expect(400, postReq(path, teacher, body)).path("error").asText()).isEqualTo("VALIDATION_FAILED");
        }
        String hall = "{\"name\":\"  大厅  \",\"capacity\":100000}";
        assertThat(ok(postReq(path, teacher, hall)).path("name").asText()).isEqualTo("大厅");
        assertThat(expect(409, postReq(path, teacher, hall.strip().replace("  ", ""))).path("error").asText())
                .isEqualTo("DUPLICATE_ROOM");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_room WHERE name='大厅'", Integer.class)).isOne();
    }

    @Test
    void batchRejectsMalformedRowsWithoutSavingTheValidFirstRow() throws Exception {
        String valid = slot(1, 1, 1);
        String row = slot(1, 1, 2);
        for (String field : List.of("date", "start", "end", "roomId")) {
            var incomplete = (com.fasterxml.jackson.databind.node.ObjectNode) om.readTree(row);
            incomplete.remove(field);
            expect(400, postReq(SESSIONS, teacher, batch("CLASS", false, valid, incomplete.toString())));
        }
        for (String bad : List.of("null", row.replace("2030", "2023"), row.replace("09:00", "11:30"),
                row.replace("09:00", "09:00:01"), row.replace("11:00", "11:00:01"),
                row.replace("09:00", "09:00:00.001"), row.replace("11:00", "11:00:00.001"))) {
            assertThat(expect(400, postReq(SESSIONS, teacher, batch("CLASS", false, valid, bad)))
                    .path("error").asText()).isEqualTo("VALIDATION_FAILED");
        }
        for (String body : List.of("{}", batch("UNKNOWN", false, valid), "{\"kind\":\"CLASS\"}",
                batch("CLASS", false), batch("CLASS", false, java.util.Collections.nCopies(101, valid).toArray(String[]::new)))) {
            expect(400, postReq(SESSIONS, teacher, body));
        }
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM campus_session WHERE course_id='sc1'", Integer.class)).isZero();
    }

    @Test
    void adjacentSessionsFitInEitherOrderAndSuggestionsStayWithinOneDay() throws Exception {
        String midday = slot(1, 1, 2);
        String early = midday.replace("09:00", "07:00").replace("11:00", "09:00");
        String late = midday.replace("09:00", "11:00").replace("11:00\"}", "13:00\"}");
        assertThat(ok(postReq(SESSIONS, teacher, batch("CLASS", false, midday, late, early, slot(1, 1, 3))))
                .path("saved").size()).isEqualTo(4);
        String path = BASE + "/suggestions";
        String query = "{\"slot\":" + slot(1, 1, 1) + ",\"weeks\":2}";
        for (String body : List.of("{}", query.replace("\"weeks\":2", "\"weeks\":0"),
                query.replace("rm1", "unknown"))) {
            expect(400, postReq(path, teacher, body));
        }
        assertThat(ok(postReq(path, teacher, query)).path("conflictWeeks")).isEmpty();
        var night = ok(postReq(path, teacher, query.replace("09:00", "23:00").replace("11:00", "23:59")));
        assertThat(night.path("availableStarts").asInt()).isEqualTo(13);
        assertThat(night.path("roomTimeline").size()).isEqualTo(13);
        assertThat(night.at("/roomTimeline/12/end").asText()).startsWith("23:59");
        assertThat(night.at("/choices/1/shiftMinutes").asInt()).isEqualTo(-15);
    }

    @Test
    void moveCannotReplaceTheCourseOrOverrideRollCall() throws Exception {
        String id = create(1, 1);
        String move = "{\"slot\":" + slot(1, 1, 2) + ",\"version\":1}";
        expect(404, putReq(SESSIONS + "/unknown", teacher, move));
        expect(400, putReq(SESSIONS + "/" + id, teacher, "{}"));
        expect(400, putReq(SESSIONS + "/" + id, teacher, move.replace("sc1", "sc2")));
        ok(postReq(BASE + "/attendance/" + id, teacher, action("MARK", "stu_0101", "PRESENT", "", 1)));
        assertThat(expect(409, putReq(SESSIONS + "/" + id, teacher, move)).path("error").asText())
                .isEqualTo("ATTENDANCE_EXISTS");
        assertThat(jdbc.queryForObject("SELECT version FROM campus_session WHERE session_id=?", Integer.class, id)).isOne();
    }

    @Test
    void invalidAttendanceNeverFreezesTheLesson() throws Exception {
        String exam = ok(postReq(SESSIONS, teacher, batch("EXAM", false, slot(1, 1, 2)))).at("/saved/0").asText();
        expect(404, getReq(BASE + "/attendance/" + exam, teacher));
        String path = BASE + "/attendance/" + create(1, 1);
        String mark = action("MARK", "stu_0101", "ABSENT", "", 1);
        expect(403, postReq(path, teacher, action("LEAVE", "stu_0101", "", "事假", 1)));
        expect(404, postReq(path, teacher, mark.replace("0101", "0103")));
        expect(409, postReq(path, teacher, mark.replace("\"sessionVersion\":1", "\"sessionVersion\":2")));
        for (String invalid : List.of(mark.replace("\"MARK\"", "null"), mark.replace("MARK", "OTHER"),
                mark.replace("ABSENT", "LATE"))) {
            expect(400, postReq(path, teacher, invalid));
        }
        assertThat(ok(getReq(path, teacher)).path("rollTaken").asBoolean(true)).isFalse();
        assertThat(ok(getReq(path, student)).at("/students/0/version").asInt()).isOne();
    }

    @Test
    void rejectedLeaveAllowsRollCallButCannotBeDecidedOrRequestedTwice() throws Exception {
        String path = BASE + "/attendance/" + create(1, 1);
        expect(400, postReq(path, student, action("LEAVE", "stu_0101", "", "假".repeat(241), 1)));
        ok(postReq(path, student, action("LEAVE", "stu_0101", "", "事假", 1)));
        expect(409, postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "", 2)));
        var row = ok(postReq(path, teacher, action("REJECT", "stu_0101", "", "", 2))).at("/students/0");
        assertThat(row.path("leaveStatus").asText()).isEqualTo("REJECTED");
        assertThat(row.path("mark").asText()).isEqualTo("UNMARKED");
        assertThat(expect(409, postReq(path, teacher, action("APPROVE", "stu_0101", "", "", 3)))
                .path("error").asText()).isEqualTo("NOT_PENDING");
        expect(409, postReq(path, student, action("LEAVE", "stu_0101", "", "再请假", 3)));
        assertThat(ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "", 3)))
                .at("/students/0/mark").asText()).isEqualTo("PRESENT");
    }

    @Test
    void duplicateMarkPreservesVersionAndStudentsOnlySeeTheirOwnRedactedHistory() throws Exception {
        String id = create(1, 1);
        String path = BASE + "/attendance/" + id;
        ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 1)));
        var repeated = ok(postReq(path, teacher, action("MARK", "stu_0101", "ABSENT", "", 2)));
        assertThat(repeated.at("/students/0/version").asInt()).isEqualTo(2);
        assertThat(repeated.path("changes")).isEmpty();
        expect(409, postReq(path, student, action("LEAVE", "stu_0101", "", "事假", 2)));
        var fixed = ok(postReq(path, teacher, action("MARK", "stu_0101", "PRESENT", "补签", 2)));
        assertThat(fixed.at("/changes/0/actorId").asText()).isEqualTo("t_01");
        var own = ok(getReq(path, student));
        assertThat(own.at("/changes/0/reason").asText()).isEqualTo("补签");
        assertThat(own.at("/changes/0/actorId").asText("")).isEmpty();
        assertThat(ok(getReq(BASE, student)).toString()).contains(id).doesNotContain("stu_0102");
        assertThat(ok(getReq(BASE, login("admin01"))).toString()).contains(id, "\"rollTaken\":true");
    }

    private String enrolled() {
        return jdbc.queryForObject("SELECT student_id FROM course_member WHERE course_id='sc4'",String.class);
    }
}
