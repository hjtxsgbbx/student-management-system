package com.example.sms.course;

import com.example.sms.ApiTestSupport;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class CoverApiTest extends ApiTestSupport {
    private static final String LIST = "/api/teacher/courses";
    private static final String EDIT = LIST + "/crs_01/cover";
    private static final String CHOICE = "{\"coverKey\":\"v1.tea.music\",\"coverRevision\":0}";
    private static final String SUGGEST = "/api/course-covers/suggest";

    @Test
    void createAndRejectInvalidTheme() throws Exception {
        var token = teacherToken();
        String body = "{\"code\":\"ART-07\",\"name\":\"品茗\",\"coverKey\":\"%s\"}";
        for (String bad : new String[]{"v1.tea.tea","v1.tea.","v1.unknown","v2.tea","v1.tea.<svg>","v1.brocade.music"}) {
            expect(400, postReq(LIST, token, body.formatted(bad)));
        }
        var row = expect(201, postReq(LIST, token, body.formatted("v1.tea")));
        assertThat(row.path("coverKey").asText()).isEqualTo("v1.tea");
        assertThat(row.path("coverRevision").asInt(-1)).isZero();
        assertThat(ok(getReq(LIST, token)).toString()).contains("v1.tea");
    }

    @Test
    void ownerOnlyAndNoStaleOverwrite() throws Exception {
        String token = teacherToken();
        expect(403, putReq(EDIT, teacher2Token(), CHOICE));
        expect(403, putReq(EDIT, studentToken(), CHOICE));
        expect(400, putReq(EDIT, token, "{}"));
        expect(400, putReq(EDIT, token, CHOICE.replace("tea", "unknown")));
        assertThat(ok(putReq(EDIT, token, CHOICE)).path("coverRevision").asInt()).isOne();
        expect(409, putReq(EDIT, token, CHOICE.replace("tea", "clay")));
        assertThat(ok(getReq(LIST, token)).toString()).contains("v1.tea.music");
        assertThat(ok(getReq("/api/teacher/gradebook", token)).toString()).contains("v1.tea.music");
        assertThat(ok(getReq("/api/student/courses", studentToken())).toString()).contains("v1.tea.music");
    }

    @Test
    void semanticRankingWorksWithoutNetworkOrLiteralMatch() throws Exception {
        String title = "{\"name\":\"拉坯与施釉\"}";
        expect(403, postReq(SUGGEST, studentToken(), title));
        expect(400, postReq(SUGGEST, teacherToken(), "{\"name\":\"  \"}"));
        var result = ok(postReq(SUGGEST, teacherToken(), title));
        assertThat(result.path("available").asBoolean()).isTrue();
        assertThat(result.at("/matches/0/motif").asText()).isEqualTo("clay");
        assertThat(result.at("/matches/0/score").asDouble()).isBetween(0.50, 1.0);
        assertThat(new CoverCatalog(false).suggest("拉坯与施釉").available()).isFalse();
    }
}
