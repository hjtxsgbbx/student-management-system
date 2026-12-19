package com.example.sms.workspace;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.awaitility.Awaitility.await;

import com.example.sms.ApiTestSupport;
import com.example.sms.workspace.dto.SaveScoresRequest;
import com.example.sms.workspace.dto.ScoreInput;
import java.math.BigDecimal;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.TestPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

/** A separate H2 database per case. Competing SQL writes model an importer outside the campus mutex. */
@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:roster_contention;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;LOCK_TIMEOUT=15000"
})
@Transactional(propagation = Propagation.NOT_SUPPORTED)
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_EACH_TEST_METHOD)
class RosterContentionTest extends ApiTestSupport {
    private static final String MEMBERS = "/api/teacher/courses/crs_04/members";
    private static final String SHEET = "/api/teacher/courses/crs_01/scoresheets/grp_01a";
    private static final String ADD = "{\"studentId\":\"stu_0101\"}";
    @Autowired PlatformTransactionManager transactions;
    @Autowired MemberService members;
    @Autowired ScoresheetService sheets;

    // Commit the competing write only after the application has read the old state and blocked
    // on our row. A sleep alone could accidentally test two sequential calls.
    private <T> T compete(Runnable lock, Callable<T> application, Runnable otherWrite) throws Exception {
        var worker = Executors.newSingleThreadExecutor();
        try {
            Future<T> request = new TransactionTemplate(transactions).execute(tx -> {
                lock.run();
                int holder = jdbc.queryForObject("SELECT SESSION_ID()", Integer.class);
                var waiting = worker.submit(application);
                await().atMost(10, TimeUnit.SECONDS).until(() -> jdbc.queryForObject("""
                        SELECT COUNT(*) FROM INFORMATION_SCHEMA.SESSIONS WHERE BLOCKER_ID=?
                        """, Integer.class, holder) == 1);
                otherWrite.run();
                return waiting;
            });
            return request.get(15, TimeUnit.SECONDS);
        } finally {
            worker.shutdownNow();
            assertThat(worker.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
        }
    }

    private void insertGroup() {
        jdbc.update("""
                INSERT INTO course_group VALUES ('concurrent-group','crs_04','cls_01','竞争写入班级',CURRENT_TIMESTAMP)
                """);
    }

    @ParameterizedTest
    @ValueSource(strings = {"group", "scoresheet", "member"})
    void concurrentInsertReusesTheCommittedGroupOrSheetWithoutDuplicatingMembers(String conflictingRow)
            throws Exception {
        String teacher = teacherToken();
        boolean groupRace = conflictingRow.equals("group");
        boolean memberRace = conflictingRow.equals("member");
        if (!groupRace) insertGroup();
        var response = compete(
                () -> jdbc.queryForObject("SELECT next_val FROM id_seq WHERE seq_name=? FOR UPDATE",
                        Integer.class, groupRace ? "group" : "scoresheet"),
                () -> postReq(MEMBERS, teacher, ADD),
                () -> {
                    if (groupRace) insertGroup();
                    else jdbc.update("""
                            INSERT INTO scoresheet VALUES ('concurrent-sheet','crs_04','concurrent-group','DRAFT',1,NULL,NULL)
                            """);
                    if (memberRace) jdbc.update("""
                            INSERT INTO course_member VALUES
                            ('crs_04','stu_0101','concurrent-group','cls_01','竞争写入班级',CURRENT_TIMESTAMP)
                            """);
                });
        if (memberRace) {
            assertThat(expect(409, response).path("error").asText()).isEqualTo("ALREADY_MEMBER");
        } else {
            assertThat(ok(response).path("groupId").asText()).isEqualTo("concurrent-group");
        }
        assertThat(jdbc.queryForList("SELECT group_id FROM course_group WHERE course_id='crs_04'", String.class))
                .containsExactly("concurrent-group");
        assertThat(jdbc.queryForList("SELECT scoresheet_id FROM scoresheet WHERE group_id='concurrent-group'",
                String.class)).containsExactly(groupRace ? "sh_06" : "concurrent-sheet");
        assertThat(jdbc.queryForList("SELECT student_id FROM course_member WHERE course_id='crs_04'", String.class))
                .containsExactly("stu_0101");
        var review = ok(postReq(MEMBERS + "/bulk", teacher, "{\"classId\":\"cls_01\",\"dryRun\":true}"));
        var retry = ok(postReq(MEMBERS + "/bulk", teacher,
                "{\"classId\":\"cls_01\",\"preview\":" + review.get("preview") + "}"));
        assertThat(retry.path("added").asInt()).isEqualTo(5);
        assertThat(retry.path("skipped").asInt()).isOne();
        assertThat(retry.path("memberTotalAfter").asInt()).isEqualTo(6);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
    }

    private void reserveLegacyIds(int number, boolean collideGroup, boolean collideSheet) {
        String groupId = collideGroup ? "grp_%02d".formatted(number) : "legacy-" + number;
        jdbc.update("INSERT INTO course_group VALUES (?,?,'cls_01','历史班级',CURRENT_TIMESTAMP)",
                groupId, "legacy-" + number);
        if (collideSheet) {
            jdbc.update("INSERT INTO scoresheet VALUES (?,?,?,'DRAFT',1,NULL,NULL)",
                    "sh_%02d".formatted(number), "legacy-" + number, groupId);
        }
    }

    @Test void staleSequenceRetriesWithFreshGroupAndSheetIdsWithoutOverwritingLegacyRows() throws Exception {
        reserveLegacyIds(6, true, true);
        var added = ok(postReq(MEMBERS, teacherToken(), ADD));
        assertThat(added.path("groupId").asText()).isEqualTo("grp_07");
        assertThat(jdbc.queryForList("SELECT scoresheet_id FROM scoresheet WHERE group_id='grp_07'", String.class))
                .containsExactly("sh_07");
        assertThat(jdbc.queryForList("SELECT course_id FROM scoresheet WHERE scoresheet_id='sh_06'", String.class))
                .containsExactly("legacy-6");
    }

    @ParameterizedTest
    @ValueSource(strings = {"group", "scoresheet"})
    void fiveIdCollisionsRollBackTheWholeAdditionIncludingTheSequence(String sequence) {
        for (int i = 6; i <= 10; i++) reserveLegacyIds(i, sequence.equals("group"), sequence.equals("scoresheet"));
        assertThatThrownBy(() -> members.addOne("t_01", "crs_04", "stu_0101", null))
                .isInstanceOf(DuplicateKeyException.class);
        assertThat(jdbc.queryForList("SELECT next_val FROM id_seq WHERE seq_name IN ('group','scoresheet')",
                Integer.class)).containsExactly(5, 5);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_member WHERE course_id='crs_04'", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM course_group WHERE course_id='crs_04'", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM scoresheet WHERE course_id='crs_04'", Integer.class)).isZero();
    }

    @Test void secondAuditSnapshotFailureRollsBackBothScoresTheVersionAndFirstEventBeforeRetry() throws Exception {
        String teacher = teacherToken();
        var before = ok(getReq(SHEET, teacher));
        var save = new SaveScoresRequest(6, List.of(new ScoreInput("stu_0101", BigDecimal.valueOf(70)),
                new ScoreInput("stu_0102", BigDecimal.valueOf(80))));
        // While the first UPDATE waits, make the second student's directory snapshot unavailable.
        assertThatThrownBy(() -> compete(
                () -> jdbc.queryForObject("""
                        SELECT student_id FROM score WHERE scoresheet_id='sh_01a' AND student_id='stu_0101' FOR UPDATE
                        """, String.class),
                () -> sheets.saveDraft("t_01", "crs_01", "grp_01a", save),
                () -> jdbc.update("UPDATE student SET student_id='unavailable' WHERE student_id='stu_0102'")))
                .hasCauseInstanceOf(IllegalStateException.class).hasRootCauseMessage("Audit snapshot was not recorded");
        jdbc.update("UPDATE student SET student_id='stu_0102' WHERE student_id='unavailable'");
        assertThat(ok(getReq(SHEET, teacher))).isEqualTo(before);
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM grade_audit_event", Integer.class)).isZero();
        String request = om.writeValueAsString(save);
        assertThat(ok(putReq(SHEET, teacher, request)).path("version").asInt()).isEqualTo(7);
        assertThat(expect(409, putReq(SHEET, teacher, request)).path("error").asText()).isEqualTo("STALE_VERSION");
        assertThat(jdbc.queryForList("""
                SELECT student_id FROM grade_audit_event WHERE from_version=6 AND to_version=7 ORDER BY student_id
                """, String.class)).containsExactly("stu_0101", "stu_0102");
        assertThat(jdbc.queryForObject("SELECT COUNT(DISTINCT request_id) FROM grade_audit_event", Integer.class)).isOne();
    }
}
