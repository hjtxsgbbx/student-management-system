package com.example.sms.directory;

import com.example.sms.ApiTestSupport;
import com.example.sms.auth.Passwords;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.StudentMapper;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicInteger;
import org.mybatis.spring.SqlSessionTemplate;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.CannotAcquireLockException;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.reset;

/** HTTP contracts, database effects and real transaction rollback on the H2 fixture. */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:directory_operations;MODE=MySQL;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE;DB_CLOSE_DELAY=-1"
})
class DirectoryOperationsTest extends ApiTestSupport {
    private static final String IMPORT = "/api/student-accounts/import";
    private static final String TRANSFER = "/api/students/stu_0101/class";
    @Autowired PlatformTransactionManager transactions;
    @Autowired SqlSessionTemplate sqlSession;
    @MockitoSpyBean Passwords passwords;
    @MockitoSpyBean SchoolClassMapper classMapper;
    @MockitoSpyBean StudentMapper studentMapper;

    @Test void previewNormalizesRowsAndNeverCreatesOrExposesCredentials() throws Exception {
        int before = studentCount();
        JsonNode body = ok(postReq(IMPORT, teacherToken(), request(" cls_01 ", true,
                List.of(row(" 2026999901 ", " 新同学 "), row("2026999902", "第二位")))));
        assertThat(body.path("dryRun").asBoolean()).isTrue();
        assertThat(body.path("valid").asBoolean()).isTrue();
        assertThat(body.path("total").asInt()).isEqualTo(2);
        assertThat(body.path("issues")).isEmpty();
        assertThat(body.path("students").get(0)).isEqualTo(om.readTree(
                "{\"row\":1,\"sno\":\"2026999901\",\"name\":\"新同学\"}"));
        assertThat(body.toString()).doesNotContain("password", "Password", "loginName", "account");
        assertThat(studentCount()).isEqualTo(before);
    }

    @Test void previewCollectsBlankDuplicateExistingAndNullRowIssues() throws Exception {
        List<Object> rows = Arrays.asList(row("2026999901", "有效"), row(" 2026999901 ", "重复"),
                row("2026010101", "已有"), row("  ", ""), null);
        JsonNode body = ok(postReq(IMPORT, teacherToken(), request("cls_01", true, rows)));
        assertThat(body.path("valid").asBoolean()).isFalse();
        assertThat(body.path("total").asInt()).isEqualTo(5);
        assertIssue(body, 2, "sno");
        assertIssue(body, 3, "sno");
        assertIssue(body, 4, "sno");
        assertIssue(body, 4, "name");
        assertIssue(body, 5, "students");
        assertThat(body.toString()).doesNotContain("initialPassword", "loginName");
        assertThat(countSno("2026999901")).isZero();
    }

    @Test void invalidCommitRejectsWholeBatchBeforeCreatingAnything() throws Exception {
        int before = studentCount();
        JsonNode body = expect(400, postReq(IMPORT, teacherToken(), request("cls_01", false,
                List.of(row("2026999901", "有效"), row("2026010101", "已存在")))));
        assertIssue(body, 2, "sno");
        assertThat(studentCount()).isEqualTo(before);
        assertThat(body.toString()).doesNotContain("initialPassword", "accountCreated\":true");
    }

    @Test void duplicateWithinCommitIsValidationErrorAndDoesNotCreateFirstRow() throws Exception {
        JsonNode body = expect(400, postReq(IMPORT, teacherToken(), request("cls_01", false,
                List.of(row("2026999901", "第一行"), row(" 2026999901 ", "第二行")))));
        assertIssue(body, 2, "sno");
        assertThat(countSno("2026999901")).isZero();
    }

    @Test void commitFlattensExistingAccountResponseAndKeepsCredentialsOutOfDirectory() throws Exception {
        jdbc.update("UPDATE student SET login_name=? WHERE student_id='stu_0408'", "s2026999901");
        String token = teacherToken();
        JsonNode body = expect(201, postReq(IMPORT, token, request("cls_01", false,
                List.of(row("2026999901", "新同学"), row("2026999902", "另一位")))));
        assertThat(body.path("dryRun").asBoolean()).isFalse();
        assertThat(body.path("total").asInt()).isEqualTo(2);
        assertThat(body.path("accounts")).hasSize(2);
        for (JsonNode account : body.path("accounts")) {
            assertThat(account.propertyStream().map(Map.Entry::getKey).toList()).containsExactlyInAnyOrder(
                    "studentId", "sno", "name", "classId", "className", "loginName", "initialPassword");
            assertThat(account.path("classId").asText()).isEqualTo("cls_01");
            assertThat(account.path("className").asText()).isEqualTo("2026计算机应用1班");
            assertThat(account.path("initialPassword").asText()).isEqualTo("123456");
            String stored = jdbc.queryForObject("SELECT password FROM student WHERE student_id=?",
                    String.class, account.path("studentId").asText());
            assertThat(stored).startsWith("$argon2id$");
            assertThat(passwords.matches(account.path("initialPassword").asText(), stored)).isTrue();
        }
        assertThat(body.path("accounts").get(0).path("loginName").asText()).isEqualTo("s2026999901-2");
        assertThat(ok(getReq("/api/classes/cls_01/students?q=20269999", token)).toString())
                .doesNotContain("initialPassword", "password");
    }

    @Test void batchUsesRandomPasswordPolicyForEveryAccount() throws Exception {
        Passwords production = new Passwords(false);
        doAnswer(call -> production.initialPassword()).when(passwords).initialPassword();
        JsonNode body = expect(201, postReq(IMPORT, teacherToken(), request("cls_01", false,
                List.of(row("2026999901", "生产一"), row("2026999902", "生产二")))));
        var generated = new HashSet<String>();
        for (JsonNode account : body.path("accounts")) {
            String initial = account.path("initialPassword").asText();
            assertThat(initial).hasSize(24).matches("[A-Za-z0-9_-]+").isNotEqualTo("123456");
            assertThat(generated.add(initial)).isTrue();
            assertThat(passwords.matches(initial, jdbc.queryForObject("SELECT password FROM student WHERE sno=?",
                    String.class, account.path("sno").asText()))).isTrue();
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null", "{}", "{\"classId\":\"cls_01\",\"students\":null}",
            "{\"classId\":\"cls_01\",\"students\":[]}",
            "{\"classId\":\"cls_01\",\"students\":[null]}",
            "{\"classId\":\"cls_01\",\"students\":[{\"sno\":{},\"name\":\"姓名\"}]}"})
    void malformedOrEmptyImportsAre400WithIssues(String payload) throws Exception {
        JsonNode body = expect(400, postReq(IMPORT, teacherToken(), payload));
        assertThat(body.path("issues")).isNotEmpty();
    }

    @Test void validatesDatabaseLengthsAndClassOnBothPreviewAndCommit() throws Exception {
        String token = teacherToken();
        for (boolean preview : List.of(true, false)) {
            JsonNode body = expect(preview ? 200 : 400, postReq(IMPORT, token,
                    request("x".repeat(33), preview, List.of(row("s".repeat(33), "名".repeat(65))))));
            JsonNode hidden = expect(preview ? 200 : 400, postReq(IMPORT, token,
                    request("cls_01", preview, List.of(row("\u200b", "\u2060\u00a0")))));
            assertIssue(hidden, 1, "sno");
            assertIssue(hidden, 1, "name");
            assertIssue(body, 0, "classId");
            assertIssue(body, 1, "sno");
            assertIssue(body, 1, "name");
            JsonNode missing = expect(preview ? 200 : 400, postReq(IMPORT, token,
                    request("missing", preview, List.of(row("2026999901", "同学")))));
            assertIssue(missing, 0, "classId");
        }
        JsonNode boundary = ok(postReq(IMPORT, token,
                request("cls_01", true, List.of(row("s".repeat(32), "名".repeat(64))))));
        assertThat(boundary.path("valid").asBoolean()).isTrue();
    }

    @Test void controlOnlyFieldsAreInvalidBeforeAnyAccountCreation() throws Exception {
        String token = teacherToken();
        for (String name : List.of("\u0000", "\u001f", "\u2003\u0000\u2003")) {
            for (boolean preview : List.of(true, false)) {
                JsonNode body = expect(preview ? 200 : 400, postReq(IMPORT, token,
                        request("cls_01", preview, List.of(row("control-field", name)))));
                assertIssue(body, 1, "name");
                if (preview) assertThat(body.path("valid").asBoolean()).isFalse();
            }
        }
        assertThat(countSno("control-field")).isZero();
    }

    @Test void previewAndCreateShareNormalizationForControlsAndUnicodeWhitespace() throws Exception {
        String token = teacherToken();
        String edge = " \u0000\u2003";
        String end = "\u2003\u0000 ";
        List<Map<String, String>> rows = List.of(row(edge + "control-clean" + end, edge + "正常姓名" + end));
        JsonNode preview = ok(postReq(IMPORT, token, request(edge + "cls_01" + end, true, rows)));
        assertThat(preview.path("valid").asBoolean()).isTrue();
        assertThat(preview.path("students").get(0).path("sno").asText()).isEqualTo("control-clean");
        assertThat(preview.path("students").get(0).path("name").asText()).isEqualTo("正常姓名");
        JsonNode account = expect(201, postReq(IMPORT, token, request(edge + "cls_01" + end, false, rows)))
                .path("accounts").get(0);
        assertThat(account.path("sno")).isEqualTo(preview.path("students").get(0).path("sno"));
        assertThat(account.path("name")).isEqualTo(preview.path("students").get(0).path("name"));
        assertThat(account.path("classId").asText()).isEqualTo("cls_01");
    }

    @Test void supplementaryCharactersCannotOverflowTheDatabaseColumns() throws Exception {
        String token = teacherToken();
        String supplementary = new String(Character.toChars(0x1F600));
        for (boolean preview : List.of(true, false)) {
            JsonNode body = expect(preview ? 200 : 400, postReq(IMPORT, token,
                    request("cls_01", preview, List.of(row(supplementary.repeat(17), supplementary.repeat(33))))));
            assertIssue(body, 1, "sno");
            assertIssue(body, 1, "name");
        }
        expect(400, patchReq(TRANSFER, token, transfer(supplementary.repeat(17), "cls_01")));
    }

    @Test void accepts100RowsInPreviewAndRejects101InPreviewAndCommit() throws Exception {
        List<Map<String, String>> rows = new ArrayList<>();
        for (int i = 0; i < 100; i++) rows.add(row("import-boundary-" + i, "学生" + i));
        String token = teacherToken();
        JsonNode valid = ok(postReq(IMPORT, token, request("cls_01", true, rows)));
        assertThat(valid.path("valid").asBoolean()).isTrue();
        assertThat(valid.path("total").asInt()).isEqualTo(100);
        rows.add(row("import-boundary-100", "超出"));
        for (boolean preview : List.of(true, false)) {
            JsonNode invalid = expect(preview ? 200 : 400,
                    postReq(IMPORT, token, request("cls_01", preview, rows)));
            assertIssue(invalid, 0, "students");
        }
        assertThat(countSno("import-boundary-0")).isZero();
    }

    @Test void commits100AccountsWithDatabaseLengthBoundaryValues() throws Exception {
        List<Map<String, String>> rows = new ArrayList<>();
        for (int i = 0; i < 100; i++) rows.add(row("batch-max-" + i, "学生" + i));
        rows.set(99, row("z".repeat(32), "名".repeat(64)));
        JsonNode body = expect(201, postReq(IMPORT, teacherToken(), request("cls_01", false, rows)));
        assertThat(body.path("total").asInt()).isEqualTo(100);
        assertThat(body.path("accounts")).hasSize(100);
        for (Map<String, String> row : rows) assertThat(countSno(row.get("sno"))).isEqualTo(1);
        assertThat(body.path("accounts").get(99).path("sno").asText()).hasSize(32);
        assertThat(body.path("accounts").get(99).path("name").asText()).hasSize(64);
    }

    @Test void previewCollectsMissingFieldsAndNullValuesWithoutCreatingRows() throws Exception {
        String payload = "{\"classId\":null,\"dryRun\":true,\"students\":[{}, {\"sno\":null,\"name\":null}]}";
        JsonNode body = ok(postReq(IMPORT, teacherToken(), payload));
        assertThat(body.path("valid").asBoolean()).isFalse();
        assertIssue(body, 0, "classId");
        assertIssue(body, 1, "sno");
        assertIssue(body, 1, "name");
        assertIssue(body, 2, "sno");
        assertIssue(body, 2, "name");
    }

    @Test void previewRejectsAnEmptyBatchWithoutCredentials() throws Exception {
        JsonNode body = ok(postReq(IMPORT, teacherToken(), request("cls_01", true, List.of())));
        assertThat(body.path("valid").asBoolean()).isFalse();
        assertIssue(body, 0, "students");
        assertThat(body.path("students")).isEmpty();
        assertThat(body.path("total").asInt()).isZero();
    }

    @Test void studentCannotUseMalformedRequestsToReachEitherOperation() throws Exception {
        String token = studentToken();
        expect(403, postReq(IMPORT, token, "{\"students\":[{\"sno\":{}}]}"));
        expect(403, patchReq(TRANSFER, token, "{\"classId\":{}}"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"sno", "login_name", "student_id"})
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void concurrentUniqueFailureReturns409AndRollsBackEarlierAccounts(String uniqueColumn) throws Exception {
        String token = teacherToken();
        String competitorId = uniqueColumn.equals("student_id") ? "stu_9902" : "directory_racer";
        String competitorSno = uniqueColumn.equals("sno") ? "2026999902" : "directory-racer";
        String competitorLogin = uniqueColumn.equals("login_name") ? "s2026999902" : "directory_racer_login";
        AtomicInteger inserts = new AtomicInteger();
        try {
            // Inject after the lock-protected allocation, immediately before the actual write.
            doAnswer(call -> {
                if (inserts.incrementAndGet() == 2) {
                    TransactionTemplate separate = new TransactionTemplate(transactions);
                    separate.setPropagationBehavior(Propagation.REQUIRES_NEW.value());
                    separate.executeWithoutResult(tx -> jdbc.update(
                            "INSERT INTO student(student_id,sno,name,class_id,login_name,password,created_at) VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                            competitorId, competitorSno, "并发竞争者", "cls_02", competitorLogin, "unused"));
                }
                return sqlSession.getMapper(StudentMapper.class).insert(call.getArgument(0));
            }).when(studentMapper).insert(any());
            JsonNode body = expect(409, postReq(IMPORT, token, request("cls_01", false,
                    List.of(row("2026999901", "应回滚"), row("2026999902", "冲突行")))));
            assertIssue(body, 2, "sno");
            assertThat(body.path("message").asText()).isNotBlank();
            assertThat(body.toString()).doesNotContain("initialPassword", "accounts");
            assertThat(countSno("2026999901")).isZero();
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM student WHERE student_id=?", Integer.class,
                    competitorId)).isEqualTo(1);
        } finally {
            reset(studentMapper);
            jdbc.update("DELETE FROM student WHERE student_id=? OR sno IN ('2026999901','2026999902')", competitorId);
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void uniquenessDeadlockDuringImportReturns409AndRollsBackEarlierAccounts() throws Exception {
        String token = teacherToken();
        AtomicInteger inserts = new AtomicInteger();
        try {
            doAnswer(call -> {
                if (inserts.incrementAndGet() == 2) {
                    throw new CannotAcquireLockException("MySQL 1213: competing unique-key inserts deadlocked");
                }
                return sqlSession.getMapper(StudentMapper.class).insert(call.getArgument(0));
            }).when(studentMapper).insert(any());
            JsonNode body = expect(409, postReq(IMPORT, token, request("cls_01", false,
                    List.of(row("2026999901", "应回滚"), row("2026999902", "冲突行")))));
            assertIssue(body, 2, "sno");
            assertThat(body.toString()).doesNotContain("initialPassword", "accounts");
            assertThat(countSno("2026999901")).isZero();
            assertThat(countSno("2026999902")).isZero();
        } finally {
            reset(studentMapper);
            jdbc.update("DELETE FROM student WHERE sno IN ('2026999901','2026999902')");
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void importHashesBeforeTakingLocksAndRechecksAfterPreparation() throws Exception {
        String token = teacherToken();
        AtomicInteger encoded = new AtomicInteger();
        try {
            doAnswer(call -> {
                assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isFalse();
                if (encoded.incrementAndGet() == 2) {
                    jdbc.update("""
                            INSERT INTO student(student_id,sno,name,class_id,created_at)
                            VALUES ('prep_race','2026987702','同时建档','cls_02',CURRENT_TIMESTAMP)
                            """);
                }
                return call.callRealMethod();
            }).when(passwords).encode(anyString());
            var rows = List.of(row("2026987701", "应回滚"), row("2026987702", "冲突行"));
            ok(postReq(IMPORT, token, request("cls_01", true, rows)));
            assertThat(encoded).hasValue(0);
            var result = expect(409, postReq(IMPORT, token, request("cls_01", false, rows)));
            assertIssue(result, 2, "sno");
            assertThat(result.toString()).doesNotContain("initialPassword", "accounts");
            assertThat(encoded).hasValue(2);
            assertThat(countSno("2026987701")).isZero();
            assertThat(countSno("2026987702")).isOne();
        } finally {
            reset(passwords);
            jdbc.update("DELETE FROM student WHERE sno IN ('2026987701','2026987702')");
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void revokedCallerCannotFinishPreparedImport() throws Exception {
        String token = teacherToken();
        try {
            doAnswer(call -> {
                jdbc.update("DELETE FROM auth_session WHERE user_id='t_01'");
                return call.callRealMethod();
            }).when(passwords).encode(anyString());
            var rows = List.of(row("2026987711", "撤销会话"));
            var denied = expect(401, postReq(IMPORT, token, request("cls_01", false, rows)));
            assertThat(denied.toString()).doesNotContain("initialPassword", "accounts");
            assertThat(countSno("2026987711")).isZero();
        } finally {
            reset(passwords);
            jdbc.update("DELETE FROM student WHERE sno='2026987711'");
        }
    }

    @Test void studentSequenceInitializesOnDemandAndSkipsLegacyIds() throws Exception {
        jdbc.update("DELETE FROM id_seq WHERE seq_name='student'");
        jdbc.update("INSERT INTO student(student_id,sno,name,class_id,created_at) VALUES('stu_0001','legacy-zero-one','存量学生','cls_01',CURRENT_TIMESTAMP)");
        JsonNode created = expect(201, postReq("/api/student-accounts", teacherToken(),
                om.writeValueAsString(Map.of("sno", "legacy-new-id", "name", "新增学生", "classId", "cls_01"))));
        assertThat(created.path("studentId").asText()).isNotEqualTo("stu_0001");
        assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM id_seq WHERE seq_name='student'", Integer.class)).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT next_val FROM id_seq WHERE seq_name='student'", Integer.class)).isGreaterThanOrEqualTo(2);
        assertThat(countSno("legacy-zero-one")).isEqualTo(1);
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void independentFallbackIdsDoNotCauseFalseSnoConflicts() throws Exception {
        assertIndependentCreates("legacy-race-a", "legacy-race-b");
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void differentSnosWithSameDerivedIdBothCreateSuccessfully() throws Exception {
        assertIndependentCreates("2026999901", "2026998801");
    }

    private void assertIndependentCreates(String firstSno, String secondSno) throws Exception {
        String token = teacherToken();
        var executor = Executors.newFixedThreadPool(2);
        CountDownLatch firstAtEncode = new CountDownLatch(1);
        CountDownLatch secondAtEncode = new CountDownLatch(1);
        CountDownLatch releaseFirst = new CountDownLatch(1);
        AtomicInteger encodes = new AtomicInteger();
        try {
            doAnswer(call -> {
                if (encodes.incrementAndGet() == 1) {
                    firstAtEncode.countDown();
                    if (!releaseFirst.await(5, TimeUnit.SECONDS)) throw new IllegalStateException("creation did not resume");
                } else secondAtEncode.countDown();
                return call.callRealMethod();
            }).when(passwords).encode(anyString());
            Future<JsonNode> first = executor.submit(() -> expect(201, postReq("/api/student-accounts", token,
                    om.writeValueAsString(Map.of("sno", firstSno, "name", "第一位", "classId", "cls_01")))));
            assertThat(firstAtEncode.await(5, TimeUnit.SECONDS)).isTrue();
            Future<JsonNode> second = executor.submit(() -> expect(201, postReq("/api/student-accounts", token,
                    om.writeValueAsString(Map.of("sno", secondSno, "name", "第二位", "classId", "cls_02")))));
            // Old MAX+1 (and unchecked derived IDs) lets both requests allocate the same ID here.
            // The sequence gate instead holds the second request until the first one commits.
            secondAtEncode.await(500, TimeUnit.MILLISECONDS);
            releaseFirst.countDown();
            JsonNode a = first.get(8, TimeUnit.SECONDS);
            JsonNode b = second.get(8, TimeUnit.SECONDS);
            assertThat(a.path("studentId").asText()).isNotEqualTo(b.path("studentId").asText());
            assertThat(countSno(firstSno)).isEqualTo(1);
            assertThat(countSno(secondSno)).isEqualTo(1);
        } finally {
            releaseFirst.countDown();
            executor.shutdownNow();
            assertThat(executor.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
            reset(passwords);
            jdbc.update("DELETE FROM student WHERE sno IN (?,?)", firstSno, secondSno);
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test void transferChangesOnlyCurrentClassAndPreservesHistoricalMembershipAndGrades() throws Exception {
        Map<String, Object> studentBefore = jdbc.queryForMap("SELECT * FROM student WHERE student_id='stu_0101'");
        var members = jdbc.queryForList("SELECT * FROM course_member WHERE student_id='stu_0101' ORDER BY course_id");
        var groups = jdbc.queryForList("SELECT * FROM course_group ORDER BY group_id");
        var scores = jdbc.queryForList("SELECT * FROM score WHERE student_id='stu_0101' ORDER BY scoresheet_id");
        var feedback = jdbc.queryForList("SELECT * FROM grade_feedback WHERE student_id='stu_0101' ORDER BY scoresheet_id");
        JsonNode body = ok(patchReq(TRANSFER, teacherToken(), transfer("cls_02", "cls_01")));
        assertThat(body).isEqualTo(om.readTree("{\"studentId\":\"stu_0101\",\"sno\":\"2026010101\","
                + "\"name\":\"张伟\",\"classId\":\"cls_02\",\"className\":\"2026计算机应用2班\",\"previousClassId\":\"cls_01\"}"));
        studentBefore.put("class_id", "cls_02");
        assertThat(jdbc.queryForMap("SELECT * FROM student WHERE student_id='stu_0101'")).isEqualTo(studentBefore);
        assertThat(jdbc.queryForList("SELECT * FROM course_member WHERE student_id='stu_0101' ORDER BY course_id")).isEqualTo(members);
        assertThat(jdbc.queryForList("SELECT * FROM course_group ORDER BY group_id")).isEqualTo(groups);
        assertThat(jdbc.queryForList("SELECT * FROM score WHERE student_id='stu_0101' ORDER BY scoresheet_id")).isEqualTo(scores);
        assertThat(jdbc.queryForList("SELECT * FROM grade_feedback WHERE student_id='stu_0101' ORDER BY scoresheet_id")).isEqualTo(feedback);
    }

    @Test void transferUsesCanonicalTargetIdReturnedByDatabaseComparison() throws Exception {
        // Model MySQL's case-insensitive ID lookup while retaining the H2 test fixture.
        doAnswer(call -> sqlSession.getMapper(StudentMapper.class).findClassByIdForUpdate("cls_01"))
                .when(studentMapper).findClassByIdForUpdate("CLS_01");
        doAnswer(call -> sqlSession.getMapper(StudentMapper.class).findClassByIdForUpdate("cls_02"))
                .when(studentMapper).findClassByIdForUpdate("CLS_02");
        String token = teacherToken();
        expect(400, patchReq(TRANSFER, token, transfer("CLS_01", "cls_01")));
        JsonNode moved = ok(patchReq(TRANSFER, token, transfer("CLS_02", "cls_01")));
        assertThat(moved.path("classId").asText()).isEqualTo("cls_02");
        assertThat(jdbc.queryForObject("SELECT class_id FROM student WHERE student_id='stu_0101'", String.class))
                .isEqualTo("cls_02");
    }

    @Test void staleTransferIs409SameClass400AndMissingStudentOrClass404() throws Exception {
        String token = teacherToken();
        expect(409, patchReq(TRANSFER, token, transfer("cls_03", "cls_02")));
        expect(400, patchReq(TRANSFER, token, transfer("cls_01", "cls_01")));
        expect(404, patchReq(TRANSFER, token, transfer("missing", "cls_01")));
        expect(404, patchReq("/api/students/missing/class", token, transfer("cls_02", "cls_01")));
        assertThat(jdbc.queryForObject("SELECT class_id FROM student WHERE student_id='stu_0101'", String.class))
                .isEqualTo("cls_01");
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null", "{}", "{\"classId\":\"cls_02\"}",
            "{\"classId\":\"cls_02\",\"expectedClassId\":null}",
            "{\"classId\":\"cls_02\",\"expectedClassId\":\"  \"}",
            "{\"classId\":null,\"expectedClassId\":\"cls_01\"}"})
    void transferRequiresBodyAndExpectedClass(String payload) throws Exception {
        expect(400, patchReq(TRANSFER, teacherToken(), payload));
    }

    @Test void transferRejectsOverlongIdentifiers() throws Exception {
        String token = teacherToken();
        expect(400, patchReq(TRANSFER, token, transfer("x".repeat(33), "cls_01")));
        expect(400, patchReq(TRANSFER, token, transfer("cls_02", "x".repeat(33))));
        expect(400, patchReq("/api/students/" + "x".repeat(33) + "/class", token, transfer("cls_02", "cls_01")));
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void transferWaitsForStudentLockAndRejectsAConcurrentClassChange() throws Exception {
        String token = teacherToken();
        var executor = Executors.newSingleThreadExecutor();
        CountDownLatch started = new CountDownLatch(1);
        try {
            Future<JsonNode> future = new TransactionTemplate(transactions).execute(tx -> {
                jdbc.queryForObject("SELECT student_id FROM student WHERE student_id='stu_0101' FOR UPDATE", String.class);
                jdbc.update("UPDATE student SET class_id='cls_02' WHERE student_id='stu_0101'");
                Future<JsonNode> pending = executor.submit(() -> {
                    started.countDown();
                    return expect(409, patchReq(TRANSFER, token, transfer("cls_03", "cls_01")));
                });
                try {
                    assertThat(started.await(5, TimeUnit.SECONDS)).isTrue();
                    assertThatThrownBy(() -> pending.get(200, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(ex);
                }
                return pending;
            });
            assertThat(future.get(8, TimeUnit.SECONDS).path("error").asText()).isNotBlank();
            assertThat(jdbc.queryForObject("SELECT class_id FROM student WHERE student_id='stu_0101'", String.class))
                    .isEqualTo("cls_02");
        } finally {
            executor.shutdownNow();
            assertThat(executor.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
            jdbc.update("UPDATE student SET class_id='cls_01' WHERE student_id='stu_0101'");
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    void classDeletionWaitsForIncomingTransferBeforeReadingAnEmptyClass() throws Exception {
        String token = teacherToken();
        String target = expect(201, postReq("/api/classes", token, "{\"name\":\"并发转班删除验证\"}"))
                .path("classId").asText();
        var executor = Executors.newSingleThreadExecutor();
        CountDownLatch enteredDelete = new CountDownLatch(1);
        CountDownLatch readStudentCount = new CountDownLatch(1);
        try {
            doAnswer(call -> {
                readStudentCount.countDown();
                return sqlSession.getMapper(SchoolClassMapper.class).countStudents(target);
            }).when(classMapper).countStudents(target);
            Future<JsonNode> future = new TransactionTemplate(transactions).execute(tx -> {
                jdbc.queryForObject("SELECT class_id FROM school_class WHERE class_id=? FOR UPDATE", String.class, target);
                Future<JsonNode> pending = executor.submit(() -> {
                    enteredDelete.countDown();
                    return expect(409, deleteReq("/api/classes/" + target, token));
                });
                try {
                    assertThat(enteredDelete.await(5, TimeUnit.SECONDS)).isTrue();
                    // Reading the empty-class count before obtaining the class gate causes a MySQL
                    // REPEATABLE READ DELETE/subquery deadlock with the incoming student UPDATE.
                    assertThat(readStudentCount.await(400, TimeUnit.MILLISECONDS)).isFalse();
                    assertThatThrownBy(() -> pending.get(200, TimeUnit.MILLISECONDS)).isInstanceOf(TimeoutException.class);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(ex);
                }
                jdbc.update("UPDATE student SET class_id=? WHERE student_id='stu_0101'", target);
                return pending;
            });
            assertThat(future.get(8, TimeUnit.SECONDS).path("error").asText()).isEqualTo("CLASS_IN_USE");
            assertThat(jdbc.queryForObject("SELECT class_id FROM student WHERE student_id='stu_0101'", String.class))
                    .isEqualTo(target);
            assertThat(jdbc.queryForObject("SELECT COUNT(*) FROM school_class WHERE class_id=?", Integer.class, target))
                    .isEqualTo(1);
        } finally {
            executor.shutdownNow();
            assertThat(executor.awaitTermination(10, TimeUnit.SECONDS)).isTrue();
            reset(classMapper);
            jdbc.update("UPDATE student SET class_id='cls_01' WHERE student_id='stu_0101'");
            jdbc.update("DELETE FROM school_class WHERE class_id=?", target);
            jdbc.update("DELETE FROM auth_session");
        }
    }

    @Test void onlyTeachersCanPreviewCommitOrTransfer() throws Exception {
        String body = request("cls_01", true, List.of(row("2026999901", "同学")));
        expect(401, postReq(IMPORT, null, body));
        expect(401, patchReq(TRANSFER, null, transfer("cls_02", "cls_01")));
        String token = studentToken();
        expect(403, postReq(IMPORT, token, body));
        expect(403, postReq(IMPORT, token, request("cls_01", false, List.of(row("2026999901", "同学")))));
        expect(403, patchReq(TRANSFER, token, transfer("cls_02", "cls_01")));
    }

    private Map<String, String> row(String sno, String name) { return Map.of("sno", sno, "name", name); }

    private String request(String classId, boolean dryRun, List<?> students) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("classId", classId);
        body.put("students", students);
        body.put("dryRun", dryRun);
        return om.writeValueAsString(body);
    }

    private String transfer(String classId, String expectedClassId) throws Exception {
        return om.writeValueAsString(Map.of("classId", classId, "expectedClassId", expectedClassId));
    }

    private int studentCount() { return jdbc.queryForObject("SELECT COUNT(*) FROM student", Integer.class); }
    private int countSno(String sno) { return jdbc.queryForObject("SELECT COUNT(*) FROM student WHERE sno=?", Integer.class, sno); }

    private void assertIssue(JsonNode body, int row, String field) {
        assertThat(body.path("issues")).anySatisfy(issue -> {
            assertThat(issue.path("row").asInt(-1)).isEqualTo(row);
            assertThat(issue.path("field").asText()).isEqualTo(field);
            assertThat(issue.path("message").asText()).isNotBlank();
        });
    }
}
