package com.example.sms.directory;

import static com.example.sms.directory.DirectoryFields.ID_LENGTH;
import static com.example.sms.directory.DirectoryFields.SNO_LENGTH;
import static com.example.sms.directory.DirectoryFields.NAME_LENGTH;

import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.directory.dto.AccountInfo;
import com.example.sms.directory.StudentAccountService.PreparedPassword;
import com.example.sms.directory.dto.CreateStudentRequest;
import com.example.sms.directory.dto.ImportStudentsRequest;
import com.example.sms.directory.dto.TransferStudentRequest;
import com.example.sms.domain.SchoolClass;
import com.example.sms.domain.Student;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.StudentMapper;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.springframework.dao.ConcurrencyFailureException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import com.example.sms.auth.AuthContext;
import com.example.sms.auth.TokenStore;
import com.example.sms.common.Times;
import org.springframework.jdbc.core.JdbcTemplate;
import java.util.UUID;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

/** Directory writes share one transaction per request, including every account in an import. */
@Service
public class DirectoryOperationsService {
    private static final int MAX_BATCH_SIZE = 100;
    private final JdbcTemplate db;
    private final StudentMapper students;
    private final SchoolClassMapper classes;
    private final StudentAccountService accounts;
    private final TransactionTemplate imports;
    private final TokenStore sessions;

    public DirectoryOperationsService(JdbcTemplate db, StudentMapper students, SchoolClassMapper classes,
                                      StudentAccountService accounts, PlatformTransactionManager transactions,
                                      TokenStore sessions) {
        this.sessions = sessions;
        this.db = db;
        this.students = students;
        this.classes = classes;
        this.accounts = accounts;
        this.imports = new TransactionTemplate(transactions);
    }

    /** Row zero identifies a request-level issue; student rows are one-based. */
    public Map<String, Object> importStudents(ImportStudentsRequest request, String token) {
        List<Map<String, Object>> issues = new ArrayList<>();
        List<Map<String, Object>> preview = new ArrayList<>();
        if (request == null) {
            throw invalidImport(List.of(issue(0, "request", "请求内容不能为空")));
        }
        String classId = normalize(request.classId());
        boolean dryRun = Boolean.TRUE.equals(request.dryRun());
        boolean validClassId = validate(classId, ID_LENGTH, 0, "classId", issues);
        if (validClassId && classes.findById(classId) == null) {
            issues.add(issue(0, "classId", "该班级不存在或已被删除"));
        }
        int total = request.students() == null ? 0 : request.students().size();
        if (total == 0 || total > MAX_BATCH_SIZE) {
            issues.add(issue(0, "students", "每批必须包含 1 至 100 名学生"));
        } else {
            List<String> snos = new ArrayList<>();
            for (int i = 0; i < total; i++) {
                int row = i + 1;
                var input = request.students().get(i);
                String sno = normalize(input == null ? null : input.sno());
                String name = normalize(input == null ? null : input.name());
                preview.add(Map.of("row", row, "sno", sno, "name", name));
                if (input == null) {
                    snos.add("");
                    issues.add(issue(row, "students", "学生条目不能为空"));
                    continue;
                }
                boolean validSno = validate(sno, SNO_LENGTH, row, "sno", issues);
                validate(name, NAME_LENGTH, row, "name", issues);
                snos.add(validSno ? sno : "");
                if (validSno) {
                    if (students.findBySno(sno) != null) {
                        issues.add(issue(row, "sno", "该学号已存在"));
                    }
                }
            }
            for (Integer row : students.findDuplicateSnoRows(snos)) {
                if (!snos.get(row - 1).isEmpty()) {
                    issues.add(issue(row, "sno", "本批次中学号重复"));
                }
            }
        }
        if (dryRun) {
            return Map.of("dryRun", true, "valid", issues.isEmpty(), "total", total,
                    "students", preview, "issues", issues);
        }
        if (!issues.isEmpty()) throw invalidImport(issues);

        // Argon2 dominates a large import. Do not hold a connection or block campus admissions
        // while hashing. Re-read the class, student numbers, logins and ID history under the lock.
        List<PreparedPassword> prepared = new ArrayList<>(total);
        for (int i = 0; i < total; i++) prepared.add(accounts.preparePassword());
        return imports.execute(tx -> {
            students.lockAccountNames();
            // An administrator can disable the caller while the batch is being prepared.
            sessions.requireActiveForMutation(AuthContext.require(), token);
            return commitImport(request, classId, prepared);
        });
    }

    private Map<String, Object> commitImport(ImportStudentsRequest request, String classId,
                                             List<PreparedPassword> prepared) {
        // Serialize with class deletion, including empty classes (the schema has no class FK).
        SchoolClass target = students.findClassByIdForUpdate(classId);
        if (target == null) {
            throw invalidImport(List.of(issue(0, "classId", "该班级不存在或已被删除")));
        }
        classId = target.getClassId();
        int total = prepared.size();
        List<Map<String, Object>> created = new ArrayList<>();
        for (int i = 0; i < total; i++) {
            var input = request.students().get(i);
            Map<String, Object> result;
            try {
                result = accounts.createInBatch(new CreateStudentRequest(normalize(input.name()),
                        normalize(input.sno()), classId, false), prepared.get(i));
            } catch (ApiException ex) {
                if (ex.getStatus() != HttpStatus.CONFLICT) throw ex;
                throw importConflict(i + 1);
            } catch (DuplicateKeyException | ConcurrencyFailureException ex) {
                // InnoDB may resolve competing unique-key inserts with a deadlock victim (1213),
                // rather than a duplicate-key exception. Both abort the entire batch with 409.
                throw importConflict(i + 1);
            }
            AccountInfo credentials = (AccountInfo) result.get("account");
            Map<String, Object> account = new LinkedHashMap<>();
            for (String field : List.of("studentId", "sno", "name", "classId", "className")) {
                account.put(field, result.get(field));
            }
            account.put("loginName", credentials.loginName());
            account.put("initialPassword", credentials.initialPassword());
            created.add(account);
        }
        return Map.of("dryRun", false, "total", total, "accounts", created);
    }

    @Transactional
    public Map<String, Object> transferStudent(String studentId, TransferStudentRequest request) {
        if (request == null) throw ValidationEx.field("request", null, "请求内容不能为空");
        studentId = requiredId(studentId, "studentId");
        String classId = requiredId(request.classId(), "classId");
        String expectedClassId = requiredId(request.expectedClassId(), "expectedClassId");
        SchoolClass target = students.findClassByIdForUpdate(classId);
        if (target == null) throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级不存在或已被删除");
        Student student = students.findByIdForUpdate(studentId);
        if (student == null) throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该学生不存在或已被删除");
        if (!Objects.equals(student.getClassId(), expectedClassId)) throw classChanged();
        classId = target.getClassId();
        if (classId.equals(student.getClassId())) {
            throw ValidationEx.field("classId", classId, "目标班级与当前班级相同");
        }
        String reason = normalize(request.reason());
        if (reason.isBlank()) reason = "班级目录调整";
        if (reason.length() > 240) throw ValidationEx.field("reason", reason, "转班原因最多 240 个字符");
        String from = classes.findById(expectedClassId).getName();
        // Only the current student class changes; joined_class_* snapshots and grades stay historical.
        if (students.updateClass(studentId, classId, expectedClassId) != 1) throw classChanged();
        var user = AuthContext.require();
        var now = Times.now();
        db.update("""
                INSERT INTO campus_transfer(transfer_id,student_id,old_class,new_class,reason,actor,effective_on,recorded_at)
                VALUES (?,?,?,?,?,?,?,?)
                """, UUID.randomUUID().toString().replace("-", ""), studentId, from, target.getName(), reason,
                user.name() + " · " + user.userId(), now.toLocalDate(), now);
        return Map.of("studentId", studentId, "sno", student.getSno(), "name", student.getName(),
                "classId", target.getClassId(), "className", target.getName(),
                "previousClassId", expectedClassId);
    }

    private static boolean validate(String value, int maxLength, int row, String field,
                                    List<Map<String, Object>> issues) {
        if (value.isEmpty()) {
            issues.add(issue(row, field, "字段不能为空"));
            return false;
        }
        if (DirectoryFields.tooLong(value, maxLength)) {
            issues.add(issue(row, field, DirectoryFields.lengthMessage("字段", maxLength)));
            return false;
        }
        return true;
    }

    private static String requiredId(String value, String field) {
        String normalized = normalize(value);
        List<Map<String, Object>> issues = new ArrayList<>();
        if (!validate(normalized, ID_LENGTH, 0, field, issues)) {
            throw ValidationEx.field(field, value, (String) issues.get(0).get("message"));
        }
        return normalized;
    }

    static Map<String, Object> issue(int row, String field, String message) {
        return Map.of("row", row, "field", field, "message", message);
    }

    private static ApiException invalidImport(List<Map<String, Object>> issues) {
        return ApiException.withDetails(HttpStatus.BAD_REQUEST, "VALIDATION_FAILED", "批量导入校验失败，未创建任何学生",
                Map.of("issues", issues));
    }

    private static ApiException importConflict(int row) {
        String message = "第 " + row + " 行的学号或账号标识在提交时发生冲突，整批已回滚，请刷新后重试";
        return ApiException.withDetails(HttpStatus.CONFLICT, "IMPORT_CONFLICT", message,
                Map.of("issues", List.of(issue(row, "sno", message))));
    }

    private static ApiException classChanged() {
        return ApiException.of(HttpStatus.CONFLICT, "CLASS_CHANGED", "该学生已被他人转班，请刷新后重试");
    }

    private static String normalize(String value) { return DirectoryFields.normalize(value); }
}
