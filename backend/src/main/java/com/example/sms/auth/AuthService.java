package com.example.sms.auth;

import com.example.sms.auth.dto.AssistedRecoveryRequest;
import com.example.sms.auth.dto.ChangePasswordRequest;
import com.example.sms.campus.CampusAccounts;
import com.example.sms.course.TeachingPolicy;
import com.example.sms.auth.dto.LoginRequest;
import com.example.sms.auth.dto.LoginResponse;
import com.example.sms.auth.dto.MeResponse;
import com.example.sms.auth.dto.RegisterRequest;
import com.example.sms.auth.dto.NavigationItem;
import com.example.sms.auth.dto.UserSummary;
import com.example.sms.common.ApiException;
import com.example.sms.common.Role;
import com.example.sms.common.ValidationEx;
import com.example.sms.domain.Student;
import com.example.sms.domain.Teacher;
import com.example.sms.mapper.StudentMapper;
import com.example.sms.mapper.TeacherMapper;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** 认证与身份。角色一律由服务器按凭据判定（BR01）。 */
@Service
public class AuthService {

    private static final List<String> COURSE_STORIES = List.of("S10", "S11", "S12", "S22");
    private static final List<String> DIRECTORY_STORIES =
            List.of("S03", "S04", "S05", "S06", "S07", "S08", "S09");
    private static final List<String> STUDENT_STORIES = List.of("S21", "S24", "S25", "S26");

    private final TeacherMapper teacherMapper;
    private final StudentMapper studentMapper;
    private final TokenStore tokenStore;
    private final CampusAccounts accounts;
    private final Passwords passwords;
    private final AccountRecovery recovery;
    private final boolean selfRegistrationEnabled;
    private final TeachingPolicy teachingPolicy;

    public AuthService(TeacherMapper teacherMapper, StudentMapper studentMapper, TokenStore tokenStore,
                       Passwords passwords, CampusAccounts accounts, AccountRecovery recovery, TeachingPolicy teachingPolicy,
                       @Value("${app.auth.self-registration-enabled:false}") boolean selfRegistrationEnabled) {
        this.teacherMapper = teacherMapper;
        this.studentMapper = studentMapper;
        this.tokenStore = tokenStore;
        this.passwords = passwords;
        this.recovery = recovery;
        this.accounts = accounts;
        this.selfRegistrationEnabled = selfRegistrationEnabled;
        this.teachingPolicy = teachingPolicy;
    }

    @Transactional
    public LoginResponse login(LoginRequest request) {
        var account = lockAccount(request.loginName().trim());
        // Passwords.matches uses a dummy hash for unknown or suspended accounts.
        if (!passwords.matches(request.password(), account == null ? null : account.hash()) || account == null) {
            throw ApiException.of(HttpStatus.UNAUTHORIZED, "BAD_CREDENTIALS", "登录名或口令不正确");
        }
        return startSession(account.user());
    }

    private LoginResponse startSession(CurrentUser user) {
        String landing = switch (user.role()) {
            case ADMIN -> "/campus/home";
            case TEACHER -> "/teacher/dashboard";
            case STUDENT -> "/student/grades";
        };
        return new LoginResponse(tokenStore.issue(user), UserSummary.of(user), landing);
    }

    private CampusAccounts.Account lockAccount(String login) {
        var admin = accounts.forLogin(login);
        if (admin != null) return admin;
        Teacher teacher = teacherMapper.findByLoginNameForUpdate(login);
        if (teacher != null) return teacherAccount(teacher);
        return studentAccount(studentMapper.findByLoginNameForUpdate(login));
    }

    private CampusAccounts.Account teacherAccount(Teacher teacher) {
        if (teacher == null || !accounts.enabled(teacher.getTeacherId())) return null;
        return new CampusAccounts.Account(new CurrentUser(teacher.getTeacherId(), teacher.getLoginName(),
                teacher.getName(), Role.TEACHER, teacher.getDepartment()), teacher.getPassword());
    }

    private CampusAccounts.Account studentAccount(Student student) {
        if (student == null || student.getLoginName() == null || student.getLoginName().isBlank()) return null;
        return new CampusAccounts.Account(new CurrentUser(student.getStudentId(), student.getLoginName(),
                student.getName(), Role.STUDENT, null), student.getPassword());
    }

    /**
     * 学生自助注册（E1-3）。
     *
     * <p>规则：注册不是"新造一个学生"，而是给**教师已建好的档案**补一个账号——
     * 学号必须已在名单中、姓名必须与名单一致，否则拒绝。这样不会被随便注册进来蹭成绩，
     * 也保留了 BR04「账号由教师掌控」的语义；区别只是口令由学生自己设。
     *
     * <p>成功后直接返回 token（注册即登录），跳转规则与普通登录一致。
     */
    @Transactional
    public LoginResponse register(RegisterRequest request) {
        String sno = trim(request.sno());
        String name = trim(request.name());
        String password = request.password();
        if (!selfRegistrationEnabled) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "学生自助注册当前未开放");
        }
        int length = password == null ? 0 : password.codePointCount(0, password.length());
        if (length < Passwords.MIN_LENGTH || length > Passwords.MAX_LENGTH) {
            throw ValidationEx.field("password", null, "口令需为 15 至 128 个字符");
        }

        if (sno.isEmpty()) {
            throw ValidationEx.field("sno", request.sno(), "学号不能为空");
        }
        if (name.isEmpty()) {
            throw ValidationEx.field("name", request.name(), "姓名不能为空");
        }
        studentMapper.lockAccountNames();
        Student student = studentMapper.findBySno(sno);
        if (student == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_IN_ROSTER",
                    "学号不在学生名单中，请联系任课教师添加后再注册");
        }
        if (!student.getName().equals(name)) {
            throw ValidationEx.field("name", request.name(), "姓名与学号不匹配");
        }
        if (student.getLoginName() != null && !student.getLoginName().isEmpty()) {
            throw ApiException.of(HttpStatus.CONFLICT, "ALREADY_REGISTERED",
                    "该学号已注册，请直接登录或使用恢复码重设口令");
        }

        String loginName = allocateLoginName("s" + sno);
        // 条件更新：只有仍未注册（login_name IS NULL）才写得进去，避免并发重复注册
        if (studentMapper.updateAccount(student.getStudentId(), loginName, passwords.encode(password)) == 0) {
            throw ApiException.of(HttpStatus.CONFLICT, "ALREADY_REGISTERED",
                    "该学号已注册，请直接登录或使用恢复码重设口令");
        }

        CurrentUser user = new CurrentUser(student.getStudentId(), loginName,
                student.getName(), Role.STUDENT, null);
        return startSession(user);
    }


    public Map<String, Object> options() {
        return Map.of("demoMode", passwords.demoMode(), "selfRegistrationEnabled", selfRegistrationEnabled,
                "minPasswordLength", Passwords.MIN_LENGTH, "maxPasswordLength", Passwords.MAX_LENGTH);
    }

    @Transactional(readOnly = true)
    public Map<String, Object> sessions(CurrentUser user, String token) {
        return tokenStore.sessions(user, token);
    }

    @Transactional
    public Map<String, Object> revokeSession(CurrentUser user, String sessionId, String token) {
        boolean current = tokenStore.revokeSession(user, sessionId, token);
        return Map.of("revoked", true, "current", current);
    }

    @Transactional
    public Map<String, Object> revokeOtherSessions(CurrentUser user, String token) {
        return Map.of("revokedCount", tokenStore.revokeOthers(user, token));
    }

    @Transactional
    public Map<String, Object> changePassword(CurrentUser user, ChangePasswordRequest request, String token) {
        if (request == null || request.currentPassword() == null || request.newPassword() == null) {
            throw ValidationEx.field("newPassword", null, "请填写当前口令和新口令");
        }
        passwords.validate(request.newPassword());
        String stored = verifyCurrent(user, request.currentPassword(), token);
        return replacePassword(user, stored, request.newPassword());
    }

    @Transactional
    public Map<String, Object> issueCode(CurrentUser user, String currentPassword, String token) {
        String stored = verifyCurrent(user, currentPassword, token);
        return recovery.issue(user, stored);
    }

    @Transactional
    public Map<String, Object> assistedRecovery(CurrentUser operator, AssistedRecoveryRequest request, String token) {
        if (operator.role() != Role.ADMIN) throw AuthContext.forbidden();
        if (!request.identityVerified()) {
            throw ValidationEx.field("identityVerified", null, "请先当面核验本人证件");
        }
        if (!"STUDENT".equals(request.targetRole()) && !"TEACHER".equals(request.targetRole())) {
            throw AuthContext.forbidden();
        }
        String id = trim(request.targetId());
        if (id.isEmpty() || id.length() > 32) throw ValidationEx.field("targetId", null, "请选择名册中的账号");
        verifyCurrent(operator, request.currentPassword(), token);

        // Lock the selected roster row and recheck the independently entered number against that row.
        CampusAccounts.Account target;
        String identifier = trim(request.identifier());
        if ("STUDENT".equals(request.targetRole())) {
            Student student = studentMapper.findByIdForUpdate(id);
            target = student != null && identifier.equals(student.getSno()) ? studentAccount(student) : null;
        } else {
            Teacher teacher = teacherMapper.findByIdForUpdate(id);
            target = teacher != null && identifier.equals(teacher.getLoginName()) ? teacherAccount(teacher) : null;
        }
        if (target == null || target.hash() == null || target.hash().isBlank()) {
            throw ApiException.of(HttpStatus.CONFLICT, "RECOVERY_TARGET_INVALID",
                    "名册信息不符、账号尚未注册或已停用，请核对后再办理");
        }
        return recovery.issueAssisted(operator, target.user(), target.hash());
    }

    @Transactional
    public Map<String, Object> recover(String loginName, String code, String newPassword) {
        passwords.validate(newPassword);
        String login = trim(loginName);
        if (login.isEmpty() || login.length() > 128) throw AccountRecovery.invalid();
        var account = lockAccount(login);
        if (account == null) throw AccountRecovery.invalid();
        String eventId = recovery.verify(account.user(), account.hash(), code);
        var result = replacePassword(account.user(), account.hash(), newPassword);
        recovery.recordAssistedCompletion(account.user(), eventId);
        return result;
    }

    private String verifyCurrent(CurrentUser user, String current, String token) {
        String stored;
        if (user.role() == Role.ADMIN) {
            var account = accounts.forLogin(user.loginName());
            if (account == null) throw badCurrentPassword();
            stored = account.hash();
        } else if (user.isTeacher()) {
            Teacher account = teacherMapper.findByIdForUpdate(user.userId());
            if (account == null) throw badCurrentPassword();
            stored = account.getPassword();
        } else {
            Student account = studentMapper.findByIdForUpdate(user.userId());
            if (account == null || account.getLoginName() == null) throw badCurrentPassword();
            stored = account.getPassword();
        }
        tokenStore.requireActiveForMutation(user, token);
        if (current == null || current.length() > 256 || !passwords.matches(current, stored)) throw badCurrentPassword();
        return stored;
    }

    private Map<String, Object> replacePassword(CurrentUser user, String stored, String next) {
        if (passwords.matches(next, stored)) {
            throw ValidationEx.field("newPassword", null, "新口令不能与当前口令相同");
        }
        String encoded = passwords.encode(next);
        if (user.role() == Role.ADMIN) accounts.updatePassword(user.userId(), encoded);
        else if (user.isTeacher()) teacherMapper.updatePassword(user.userId(), encoded);
        else studentMapper.updatePassword(user.userId(), encoded);
        revokeCredentials(user);
        return Map.of("changed", true, "reauthenticate", true);
    }

    /** The account update/delete already holds the row lock, preventing concurrent issue. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void revokeCredentials(CurrentUser user) {
        tokenStore.revokeAll(user);
        recovery.revoke(user);
    }

    private static ApiException badCurrentPassword() {
        return ApiException.of(HttpStatus.FORBIDDEN, "CURRENT_PASSWORD_INVALID", "当前口令不正确");
    }

    /** 学号撞了登录名时自动加后缀（与教师添加学生时同一套规则）。 */
    private String allocateLoginName(String baseName) {
        String candidate = baseName;
        int suffix = 1;
        while (studentMapper.countByLoginName(candidate) > 0) {
            suffix++;
            candidate = baseName + "-" + suffix;
        }
        return candidate;
    }

    private static String trim(String value) {
        return value == null ? "" : value.trim();
    }

    @Transactional(readOnly = true)
    public MeResponse me(CurrentUser user) {
        return new MeResponse(user.userId(), user.loginName(), user.name(), user.role().name(),
                subtitleOf(user), navigationOf(user), teachingPolicy.coreTeaching());
    }

    /** 顶栏用户条的副文字：教师显示部门，学生显示当前班级。 */
    private String subtitleOf(CurrentUser user) {
        if (!user.isStudent()) {
            return user.department();
        }
        Student student = studentMapper.findById(user.userId());
        return student == null ? null : student.getClassName();
    }

    /** 按身份下发工作区入口。学生课程目录与成绩查询共享原有权限。 */
    private List<NavigationItem> navigationOf(CurrentUser user) {
        if (user.role() == Role.ADMIN) {
            return List.of(new NavigationItem("campus", "教务中心", "/campus/home", List.of()),
                    new NavigationItem("directory", "班级目录", "/campus/roster", List.of()));
        }
        if (user.isTeacher()) {
            return List.of(
                    new NavigationItem("courses", "我的课程", "/teacher/courses", COURSE_STORIES),
                    new NavigationItem("directory", "班级与学生目录", "/teacher/classes", DIRECTORY_STORIES));
        }
        if (teachingPolicy.coreTeaching()) {
            return List.of(new NavigationItem("grades", "成绩", "/student/grades", STUDENT_STORIES));
        }
        return List.of(
                new NavigationItem("today", "今日", "/student/today", List.of()),
                new NavigationItem("courses", "课程", "/student/courses", STUDENT_STORIES),
                new NavigationItem("grades", "成绩", "/student/grades", STUDENT_STORIES),
                new NavigationItem("campus", "服务", "/campus/home", List.of()));
    }

    /** 退出只清当前客户端这一个会话（BR14）。 */
    public void logout(String token) {
        tokenStore.revoke(token);
    }
}
