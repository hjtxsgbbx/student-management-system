package com.example.sms.directory;

import com.example.sms.auth.AuthService;
import com.example.sms.auth.CurrentUser;
import com.example.sms.auth.Passwords;

import com.example.sms.common.ApiException;
import com.example.sms.common.IdGenerator;
import com.example.sms.common.Ids;
import com.example.sms.common.Role;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.directory.dto.AccountInfo;
import com.example.sms.directory.dto.CreateStudentRequest;
import com.example.sms.directory.dto.PreviewInfo;
import com.example.sms.domain.SchoolClass;
import com.example.sms.domain.Student;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.StudentMapper;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * P4「添加学生」：账号与档案<b>一起成功或一起失败</b>（BR04）。
 *
 * <p>凭据只在创建结果里出现一次（BR04），列表与详情永不返回口令。
 */
@Service
public class StudentAccountService {

    private static final String PREVIEW_PASSWORD_HINT = "创建成功后一次性显示";

    private final StudentMapper studentMapper;
    private final SchoolClassMapper classMapper;
    private final Passwords passwords;
    private final IdGenerator ids;
    private final AuthService auth;

    public StudentAccountService(StudentMapper studentMapper, SchoolClassMapper classMapper,
                                 Passwords passwords, IdGenerator ids, AuthService auth) {
        this.studentMapper = studentMapper;
        this.classMapper = classMapper;
        this.passwords = passwords;
        this.ids = ids;
        this.auth = auth;
    }

    /**
     * 添加学生。dryRun=true 时只做账号预览，不落库。
     */
    @Transactional
    public Map<String, Object> create(CreateStudentRequest request) {
        return create(request, null);
    }

    /** Internal only. Never place a prepared password in the request, preview, logs or an error. */
    static final class PreparedPassword {
        private final String initial;
        private final String encoded;

        private PreparedPassword(Passwords passwords) {
            this.initial = passwords.initialPassword();
            this.encoded = passwords.encode(initial);
        }
    }

    PreparedPassword preparePassword() {
        return new PreparedPassword(passwords);
    }

    /** The batch transaction holds the campus and target class locks for all rows. */
    @Transactional(propagation = Propagation.MANDATORY)
    Map<String, Object> createInBatch(CreateStudentRequest request, PreparedPassword prepared) {
        return create(request, prepared);
    }

    private Map<String, Object> create(CreateStudentRequest request, PreparedPassword prepared) {
        String name = DirectoryFields.normalize(request.name());
        String sno = DirectoryFields.normalize(request.sno());
        String classId = DirectoryFields.normalize(request.classId());

        if (name.isEmpty()) {
            throw ValidationEx.field("name", request.name(), "姓名不能为空");
        }
        if (sno.isEmpty()) {
            throw ValidationEx.field("sno", request.sno(), "学号不能为空");
        }
        if (classId.isEmpty()) {
            throw ValidationEx.field("classId", request.classId(), "必须选择班级");
        }

        if (prepared == null && !Boolean.TRUE.equals(request.dryRun())) studentMapper.lockAccountNames();
        SchoolClass clazz = classMapper.findById(classId);
        if (clazz == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级已被删除");
        }

        // 学号冲突：提示与谁冲突，同时保证不留下多余账号
        Student conflict = studentMapper.findBySno(sno);
        if (conflict != null) {
            Map<String, Object> conflictWith = new LinkedHashMap<>();
            conflictWith.put("studentId", conflict.getStudentId());
            conflictWith.put("sno", conflict.getSno());
            conflictWith.put("name", conflict.getName());

            Map<String, Object> atomicity = new LinkedHashMap<>();
            atomicity.put("accountCreated", false);
            atomicity.put("profileCreated", false);

            Map<String, Object> details = new LinkedHashMap<>();
            details.put("conflictWith", conflictWith);
            details.put("atomicity", atomicity);

            throw ApiException.withDetails(HttpStatus.CONFLICT, "SNO_TAKEN",
                    "该学号已存在", details);
        }

        String baseName = "s" + sno;
        String loginName = allocateLoginName(baseName);
        boolean baseNameTaken = !loginName.equals(baseName);

        if (Boolean.TRUE.equals(request.dryRun())) {
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("preview", new PreviewInfo(loginName, PREVIEW_PASSWORD_HINT,
                    clazz.getClassId(), clazz.getName()));
            return body;
        }

        Student row = new Student();
        row.setStudentId(newStudentId(sno));
        row.setSno(sno);
        row.setName(name);
        row.setClassId(clazz.getClassId());
        row.setLoginName(loginName);
        PreparedPassword password = prepared == null ? preparePassword() : prepared;
        row.setPassword(password.encoded);
        row.setCreatedAt(Times.now());
        try {
            studentMapper.insert(row);
        } catch (DuplicateKeyException e) {
            // 并发下两个请求同时加同一个学号：交给上层当"学号已存在"处理，不要 500
            Student now = studentMapper.findBySno(sno);
            Map<String, Object> conflictWith = new LinkedHashMap<>();
            conflictWith.put("studentId", now == null ? null : now.getStudentId());
            conflictWith.put("sno", sno);
            conflictWith.put("name", now == null ? null : now.getName());
            Map<String, Object> atomicity = new LinkedHashMap<>();
            atomicity.put("accountCreated", false);
            atomicity.put("profileCreated", false);
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("conflictWith", conflictWith);
            details.put("atomicity", atomicity);
            throw ApiException.withDetails(HttpStatus.CONFLICT, "SNO_TAKEN", "该学号已存在", details);
        }

        AccountInfo account = new AccountInfo(loginName, password.initial, true,
                baseNameTaken ? baseName : null, baseNameTaken ? Boolean.TRUE : null);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("studentId", row.getStudentId());
        body.put("sno", row.getSno());
        body.put("name", row.getName());
        body.put("classId", clazz.getClassId());
        body.put("className", clazz.getName());
        body.put("account", account);
        return body;
    }

    /** 删除学生：已加入课程或仍有成绩关联 → 拒绝（BR06）。 */
    @Transactional
    public void delete(String studentId) {
        // Same campus lock as account creation and admissions. Check tickets before releasing an ID.
        studentMapper.lockAccountNames();
        Student student = studentMapper.findById(studentId);
        if (student == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该学生已被删除");
        }

        int memberships = studentMapper.countCourseMemberships(studentId);
        int scoreCount = studentMapper.countScores(studentId);
        if (memberships > 0 || scoreCount > 0) {
            List<String> joinedCourses = studentMapper.findCourseIdsByStudent(studentId);

            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("sno", student.getSno());
            relation.put("name", student.getName());
            relation.put("joinedCourses", joinedCourses);
            relation.put("scoreRecordCount", scoreCount);

            String message = memberships > 0
                    ? "该学生已加入课程，无法删除"
                    : "该学生仍有成绩关联，无法删除";
            throw ApiException.withDetails(HttpStatus.CONFLICT, "STUDENT_IN_COURSE", message,
                    Map.of("relation", relation));
        }
        if (studentMapper.hasAcademicRecord(studentId)) {
            throw ApiException.of(HttpStatus.CONFLICT, "ACADEMIC_HISTORY", "存在教务申请或预选记录，不能删除该学生");
        }
        if (studentMapper.hasWaitlistTicket(studentId)) {
            throw ApiException.of(HttpStatus.CONFLICT, "STUDENT_WAITLISTED",
                    "该学生仍有候补记录，请先在选课页取消候补再删除");
        }
        // 条件删除兜底：预检与删除之间仍可能有人把他加进课程 / 录了成绩
        int deleted = studentMapper.deleteIfUnreferenced(studentId);
        if (deleted == 0) {
            Student still = studentMapper.findById(studentId);
            if (still == null) {
                throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该学生已被删除");
            }
            int nowMemberships = studentMapper.countCourseMemberships(studentId);
            int nowScores = studentMapper.countScores(studentId);
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("sno", still.getSno());
            relation.put("name", still.getName());
            relation.put("joinedCourses", studentMapper.findCourseIdsByStudent(studentId));
            relation.put("scoreRecordCount", nowScores);
            String message = nowMemberships > 0
                    ? "该学生已加入课程，无法删除"
                    : "该学生仍有成绩关联，无法删除";
            throw ApiException.withDetails(HttpStatus.CONFLICT, "STUDENT_IN_COURSE", message,
                    Map.of("relation", relation));
        }
        // A later registration can reuse a derived student ID.
        auth.revokeCredentials(new CurrentUser(student.getStudentId(), student.getLoginName(),
                student.getName(), Role.STUDENT, null));
    }

    /** 基础名被占用时自动加后缀，并把<b>最终</b>登录名返回（E4-6.suffixAllocated）。 */
    private String allocateLoginName(String baseName) {
        String candidate = baseName;
        int suffix = 1;
        while (studentMapper.countByLoginName(candidate) > 0) {
            suffix++;
            candidate = baseName + "-" + suffix;
        }
        return candidate;
    }

    private String newStudentId(String sno) {
        // The existing four counters do not include student. Upsert also holds this row's
        // exclusive lock through insert/commit, serializing derived-ID decisions as well.
        studentMapper.ensureStudentIdSequence();
        String derived = Ids.studentIdOf(sno);
        if (derived != null && available(derived)) {
            return derived;
        }
        String candidate;
        do {
            candidate = ids.next("student", "stu_", 4);
            // Current reads see the previous creator after waiting under MySQL REPEATABLE READ.
        } while (!available(candidate));
        return candidate;
    }

    private boolean available(String id) {
        return studentMapper.findByIdForUpdate(id) == null && !studentMapper.hasStudentHistory(id);
    }
}
