package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import java.util.HashSet;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class OfficeQueriesTest extends ApiTestSupport {
    private static final String OVERVIEW="/api/campus/overview";
    private static final String HISTORY="/api/campus/history";

    @Test void countsAllCoursesButReturnsOnlyOnePageAndTheActualSmallestRooms() throws Exception {
        String admin=login("admin01");
        jdbc.update("INSERT INTO campus_term VALUES ('large','分页学期','2001-01-01','2199-01-01')");
        jdbc.update("INSERT INTO campus_room VALUES ('r-small','小考场',9)");
        for (int i=0;i<=1000;i++) {
            String id="page"+(1000+i);
            jdbc.update("INSERT INTO course(course_id,code,name,owner_teacher_id,created_at) VALUES (?,?,?,'t_01','2026-01-01')",id,id,id);
            jdbc.update("INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES (?,'large',?,3,20)",id,id);
            jdbc.update("""
                    INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at)
                    VALUES (?,?,'r-small','EXAM',?,'08:00:00','09:00:00')
                    """,id,id,java.time.LocalDate.of(2100,1,1).plusDays(i));
        }
        String path=OVERVIEW+"?termId=large&size=100";
        var first=ok(getReq(path,admin));
        var last=ok(getReq(path+"&page=999",admin));
        assertThat(first.path("total").asInt()).isEqualTo(1001);
        assertThat(first.path("occupancy").path("seats").asInt()).isEqualTo(9009);
        assertThat(first.path("courses").size()).isEqualTo(100);
        assertThat(first.path("limits").size()).isEqualTo(100);
        assertThat(first.path("sessions").size()).isEqualTo(4);
        assertThat(first.path("courses").get(0).path("course_id").asText()).isEqualTo("page1000");
        assertThat(last.path("page").asInt()).isEqualTo(11);
        assertThat(last.path("courses").size()).isOne();
        assertThat(last.path("courses").get(0).path("course_id").asText()).isEqualTo("page2000");
        assertThat(ok(getReq(OVERVIEW+"?termId=unknown",admin)).path("total").asInt()).isZero();
        expect(400,getReq(OVERVIEW+"?size=101",admin));
        expect(403,getReq(path,teacherToken()));
        expect(403,getReq(path,studentToken()));
        assertThat(ok(getReq(OVERVIEW,teacher2Token())).toString()).doesNotContain("page2000","alertCounts");
    }

    @Test void historyIncludesTheOldestEntryAndUsesStableDateAndIdOrdering() throws Exception {
        String admin=login("admin01");
        for (int i=0;i<151;i++) {
            String id="audit"+(1000+i);
            String stamp=i==0?"2026-01-01 23:59:59.999999":"2026-01-02 00:00:00";
            jdbc.update("INSERT INTO campus_log VALUES (?,'教务','调整',?,?)",id,id,stamp);
            if (i<101) jdbc.update("""
                    INSERT INTO campus_transfer VALUES (?,'gone','甲','乙',?,'教务','2026-01-01',?)
                    """,id,id,stamp);
        }
        for (String kind : new String[]{"log","transfers"}) {
            String url=HISTORY+"?kind="+kind+"&q=audit";
            var ids=new HashSet<String>();
            int total=kind.equals("log")?151:101;
            for (int i=1;i<=total/50+1;i++) {
                var data=ok(getReq(url+"&size=50&page="+i,admin));
                assertThat(data.path("total").asInt()).isEqualTo(total);
                for (var row:data.get("rows")) assertThat(ids.add(row.get(kind.equals("log")?"event_id":"transfer_id").asText())).isTrue();
            }
            assertThat(ids).hasSize(total).contains("audit1000");
            assertThat(ok(getReq(url+"&end=2026-01-01",admin)).path("total").asInt()).isOne();
            assertThat(ok(getReq(url+"&start=2026-01-02",admin)).path("total").asInt()).isEqualTo(total-1);
            expect(403,getReq(url,teacherToken()));
            expect(403,getReq(url,studentToken()));
        }
        expect(400,getReq(HISTORY+"?kind=invalid",admin));
        expect(400,getReq(HISTORY+"?start=2026-06-01&end=2026-05-31",admin));
    }

    @Test void fullSectionDisappearsFromBothSummaryAndDetailsAfterAnIncrease() throws Exception {
        String admin=login("admin01");
        jdbc.update("INSERT INTO campus_term VALUES ('open','测试学期','2001-01-01','2199-01-01')");
        String id=ok(postReq("/api/campus/offerings",admin,"""
                {"teacherId":"t_01","code":"AB-1","name":"测试","termId":"open","capacity":1,"credits":3}
                """)).get("courseId").asText();
        ok(postReq("/api/schedule/enroll/"+id,studentToken(),"{}"));
        String path=OVERVIEW+"?category=full&termId=open";
        var before=ok(getReq(path,admin));
        assertThat(before.at("/alertCounts/full").asInt()).isOne();
        assertThat(before.at("/alerts/rows/0/course_id").asText()).isEqualTo(id);
        assertThat(before.path("alertTotal").asInt()).isOne();
        ok(putReq("/api/campus/offerings/"+id,admin,"""
                {"expectedTeacherId":"t_01","revision":0,"code":"AB-1","name":"测试","capacity":3}
                """));
        var after=ok(getReq(path,admin));
        assertThat(after.at("/alertCounts/full").asInt()).isZero();
        assertThat(after.at("/alerts/rows").size()).isZero();
        assertThat(after.path("alertTotal").asInt()).isZero();
        assertThat(after.at("/occupancy/available").asInt()).isEqualTo(2);
        expect(400,getReq(OVERVIEW+"?category=no",admin));
    }
}
