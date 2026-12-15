package com.example.sms.campus;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class PortalPagingTest extends ApiTestSupport {
    @Test void inboxCountsAllUnreadAndFindsOlderMessagesWithinTheCurrentAccount() throws Exception {
        String teacher = teacherToken(), other = teacher2Token();
        for (int n=0; n<151; n++) {
            jdbc.update("""
                    INSERT INTO campus_notice(notice_id,recipient_role,recipient,summary,tab_name,event_key,sent_at)
                    VALUES (?, 'TEACHER','t_01',?, 'home', ?, CURRENT_TIMESTAMP)
                    """, "msg"+n, "课次"+n+"号", "paging"+n);
        }
        String path = "/api/campus/notices";
        var first = ok(getReq(path + "?size=50", teacher));
        assertThat(first.path("total").asInt()).isEqualTo(151);
        assertThat(first.path("notices").size()).isEqualTo(50);
        assertThat(ok(getReq("/api/campus/overview", teacher)).path("unread").asInt()).isEqualTo(151);
        var last = ok(getReq(path + "?size=50&page=20", teacher));
        assertThat(last.path("page").asInt()).isEqualTo(4);
        assertThat(last.path("notices").size()).isEqualTo(1);
        String id = last.path("notices").get(0).path("notice_id").asText();
        String query = path + "?q=课次" + id.substring(3) + "号";
        assertThat(ok(getReq(query, other)).path("total").asInt()).isZero();
        assertThat(ok(getReq(query, teacher)).path("total").asInt()).isEqualTo(1);
        ok(postReq(path + "/" + id + "/read", teacher, "{}"));
        var unread = ok(getReq(query + "&unreadOnly=true", teacher));
        assertThat(unread.path("total").asInt()).isZero();
        assertThat(unread.path("unread").asInt()).isEqualTo(150);
        assertThat(ok(getReq(query, teacher)).path("total").asInt()).isEqualTo(1);
    }

    @Test void directoryIncludesRowsBeyondTheFirstHundredAndKeepsTheSearchAcrossPages() throws Exception {
        String token = login("admin01");
        for (int n=100; n<=202; n++) {
            jdbc.update("""
                    INSERT INTO student(student_id,sno,name,login_name,password,created_at)
                    VALUES (?,?,?,?,?,CURRENT_TIMESTAMP)
                    ""","page"+n, "2099123"+n, "页码"+n, "page"+n, "demo");
        }
        String path = "/api/campus/directory?q=2099123&size=100&page=2";
        var last = ok(getReq(path,token));
        assertThat(last.path("total").asInt()).isEqualTo(103);
        assertThat(last.path("students").size()).isEqualTo(3);
        assertThat(last.path("students").get(0).path("sno").asText()).isEqualTo("2099123200");
        expect(403, getReq(path, teacherToken()));
        expect(400, getReq("/api/campus/directory?page=0",token));
    }
}
