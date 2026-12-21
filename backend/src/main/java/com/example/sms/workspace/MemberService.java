package com.example.sms.workspace;

import com.example.sms.audit.RosterHistory;
import com.example.sms.audit.RosterHistory.Action;
import com.example.sms.common.ApiException;
import com.example.sms.common.IdGenerator;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseService;
import com.example.sms.domain.Course;
import com.example.sms.domain.CourseGroup;
import com.example.sms.domain.CourseMember;
import com.example.sms.domain.MemberRow;
import com.example.sms.domain.SchoolClass;
import com.example.sms.domain.Scoresheet;
import com.example.sms.domain.Student;
import com.example.sms.mapper.CourseGroupMapper;
import com.example.sms.mapper.CourseMemberMapper;
import com.example.sms.mapper.SchoolClassMapper;
import com.example.sms.mapper.ScoresheetMapper;
import com.example.sms.mapper.StudentMapper;
import com.example.sms.mapper.TeacherMapper;
import com.example.sms.workspace.dto.BulkMemberRequest;
import com.example.sms.workspace.dto.GroupItem;
import com.example.sms.workspace.dto.MemberItem;
import com.example.sms.workspace.dto.MemberPreview;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import com.example.sms.schedule.EnrollmentGuard;
import com.example.sms.results.ResultPublication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * P5 成员区：E5-1 ~ E5-4。
 *
 * <p>分组依据是<b>加入时的班级</b>（快照），学生转班后分组不变（BR05）。
 *
 * <p>Q04（成绩单锁定后能否新增成员）在设计稿里<b>未决</b>，因此这里不擅自定为规则，
 * 而是由配置 {@code app.rules.q04-reject-new-member-when-locked} 显式开关，
 * 默认锁定名单，历史兼容模式可关闭。
 */
@Service
public class MemberService {

    private final RosterHistory history;
    private final CourseService courseService;
    private final GroupFinder groupFinder;
    private final CourseMemberMapper memberMapper;
    private final CourseGroupMapper groupMapper;
    private final ScoresheetMapper scoresheetMapper;
    private final StudentMapper studentMapper;
    private final SchoolClassMapper classMapper;
    private final TeacherMapper teacherMapper;
    private final IdGenerator idGenerator;

    private final EnrollmentGuard enrollment;
    private final ResultPublication publication;
    private final boolean q04RejectWhenLocked;

    public MemberService(CourseService courseService, RosterHistory history,
                         GroupFinder groupFinder,
                         CourseMemberMapper memberMapper,
                         CourseGroupMapper groupMapper,
                         ScoresheetMapper scoresheetMapper,
                         StudentMapper studentMapper,
                         SchoolClassMapper classMapper,
                         TeacherMapper teacherMapper,
                         IdGenerator idGenerator,
                         EnrollmentGuard enrollment, ResultPublication publication,
                         @Value("${app.rules.q04-reject-new-member-when-locked:true}")
                         boolean q04RejectWhenLocked) {
        this.history = history;
        this.courseService = courseService;
        this.groupFinder = groupFinder;
        this.memberMapper = memberMapper;
        this.groupMapper = groupMapper;
        this.scoresheetMapper = scoresheetMapper;
        this.studentMapper = studentMapper;
        this.classMapper = classMapper;
        this.teacherMapper = teacherMapper;
        this.idGenerator = idGenerator;
        this.enrollment = enrollment;
        this.publication = publication;
        this.q04RejectWhenLocked = q04RejectWhenLocked;
    }

    /** E5-1：课程成员，按加入时班级分组。 */
    @Transactional(readOnly = true)
    public Map<String, Object> getMembers(String teacherId, String courseId) {
        Course course = courseService.requireOwnedCourse(teacherId, courseId);

        List<GroupItem> groups = groupMapper.findByCourse(courseId).stream()
                .map(row -> new GroupItem(row.getGroupId(), row.getScoresheetId(), row.getClassId(),
                        row.getClassName(), row.getMemberCount() == null ? 0 : row.getMemberCount(),
                        "CONFIRMED".equals(row.getStatus())))
                .toList();

        List<MemberItem> members = memberMapper.findByCourse(courseId).stream()
                .map(row -> new MemberItem(row.getStudentId(), row.getSno(), row.getName(),
                        row.getGroupId(), row.getJoinedClassName(), row.getScore() != null,
                        row.getExamState(), row.hasComponents(), row.getRosterVersion()))
                .toList();

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("courseId", course.getCourseId());
        body.put("courseVersion", MemberPreview.courseVersion(course));
        body.put("code", course.getCode());
        body.put("name", course.getName());
        body.put("ownerTeacherId", course.getOwnerTeacherId());
        body.put("ownerName", teacherMapper.findNameById(course.getOwnerTeacherId()));
        body.put("memberTotal", memberMapper.countByCourse(courseId));
        body.put("groupCount", groups.size());
        body.put("groups", groups);
        body.put("members", members);
        return body;
    }

    /**
     * E5-2：按班批量加入（dryRun=true 只预览）。
     *
     * <p>注意 {@code autoSyncNewStudents:false}：之后该班新增的学生不会自动入课，
     * 这条要落在界面上，不能只写在文档里。
     */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> addBulk(String teacherId, String courseId, BulkMemberRequest request) {
        enrollment.lock();
        Course course = courseService.requireOwnedCourseForWrite(teacherId, courseId);
        String courseVersion = MemberPreview.courseVersion(course);
        if (request.expectedCourseVersion() != null)
            MemberPreview.verifyCourse(courseVersion, request.expectedCourseVersion());

        String classId = request.classId() == null ? "" : request.classId().trim();
        if (classId.isEmpty()) {
            throw ValidationEx.field("classId", request.classId(), "必须选择班级");
        }
        SchoolClass clazz = studentMapper.findClassByIdForUpdate(classId);
        if (clazz == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级已被删除");
        }

        // Lock incoming transfers via the class, and outgoing transfers via the current students.
        List<Student> classStudents = studentMapper.findByClassForUpdate(classId);
        var seats = memberMapper.classRoster(courseId, classId).stream()
                .collect(Collectors.toMap(MemberRow::getStudentId, row -> row));

        List<Student> toAdd = new ArrayList<>();
        int alreadyMember = 0;
        for (Student student : classStudents) {
            if (seats.get(student.getStudentId()).getGroupId() != null) {
                alreadyMember++;
            } else {
                toAdd.add(student);
            }
        }

        boolean dryRun = Boolean.TRUE.equals(request.dryRun());
        var currentPreview = MemberPreview.of(courseVersion, clazz, classStudents, toAdd, seats);
        if (!dryRun && request.preview() != null) currentPreview.verify(request.preview(), toAdd.isEmpty());
        if (!toAdd.isEmpty()) {
            CourseGroup current = groupMapper.findByCourseAndClass(courseId, classId);
            if (current != null) rejectWhenLockedIfConfigured(current);
            enrollment.checkAdd(courseId, toAdd.stream().map(Student::getStudentId).toList());
        }
        if (dryRun) {
            List<Map<String, Object>> roster = new ArrayList<>();
            for (Student student : classStudents) {
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("sno", student.getSno());
                row.put("name", student.getName());
                row.put("action", seats.get(student.getStudentId()).getGroupId() != null
                        ? "SKIP_ALREADY_MEMBER" : "ADD");
                roster.add(row);
            }
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("className", clazz.getName());
            body.put("classStudentCount", classStudents.size());
            body.put("alreadyMember", alreadyMember);
            body.put("toAdd", toAdd.size());
            body.put("sample", roster.stream().limit(3).toList());
            body.put("roster", roster);
            body.put("preview", currentPreview);
            return body;
        }

        if (request.preview() == null) {
            throw ApiException.of(HttpStatus.CONFLICT, "PREVIEW_REQUIRED", "请先预览并核对班级名单，再确认加入。");
        }
        int addedNow = 0;
        if (!toAdd.isEmpty()) {
            CourseGroup group = ensureGroup(courseId, clazz);
            rejectWhenLockedIfConfigured(group);
            scoresheetMapper.advanceRosterVersion(group.getGroupId());
            for (Student student : toAdd) {
                if (insertMemberIfAbsent(courseId, student.getStudentId(), group, Action.JOINED)) addedNow++;
            }
            enrollment.clearJoinedTickets(courseId);
        }

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("added", addedNow);
        // 预检时已在课程的 + 并发期间被别人加进去的，都算 skipped
        body.put("skipped", alreadyMember + (toAdd.size() - addedNow));
        body.put("memberTotalAfter", memberMapper.countByCourse(courseId));
        body.put("autoSyncNewStudents", false);
        body.put("note", "之后该班级新增的学生不会自动进入本课程，需要再次执行批量加入");
        return body;
    }

    /** E5-3：单人加入。已在本课程 → 409 ALREADY_MEMBER。 */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> addOne(String teacherId, String courseId, String studentId,
                                      String expectedCourseVersion) {
        enrollment.lock();
        Course course = courseService.requireOwnedCourseForWrite(teacherId, courseId);
        if (expectedCourseVersion != null || (course.getOfferingRevision() != null && course.getOfferingRevision() > 0))
            MemberPreview.verifyCourse(MemberPreview.courseVersion(course), expectedCourseVersion);

        String id = studentId == null ? "" : studentId.trim();
        if (id.isEmpty()) {
            throw ValidationEx.field("studentId", studentId, "必须选择学生");
        }
        Student student = studentMapper.findByIdForUpdate(id);
        if (student == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该学生已被删除");
        }

        CourseMember existing = memberMapper.find(courseId, id);
        if (existing != null) {
            Map<String, Object> existingInfo = new LinkedHashMap<>();
            existingInfo.put("studentId", student.getStudentId());
            existingInfo.put("sno", student.getSno());
            existingInfo.put("name", student.getName());
            existingInfo.put("joinedClassName", existing.getJoinedClassName());
            SchoolClass current = student.getClassId() == null ? null : classMapper.findById(student.getClassId());
            existingInfo.put("currentClassName", current == null ? null : current.getName());
            MemberRow record = memberMapper.findRecord(courseId, id);
            existingInfo.put("score", record == null ? null : record.getScore());
            existingInfo.put("examState", record == null ? null : record.getExamState());

            throw ApiException.withDetails(HttpStatus.CONFLICT, "ALREADY_MEMBER",
                    "该学生已在本人课程中", Map.of("existing", existingInfo));
        }

        // 加入时的班级：学生没有班级也能加，但分组需要班级快照
        String classId = student.getClassId();
        if (classId == null) {
            throw ValidationEx.field("studentId", id, "该学生尚未分班，无法确定加入时的班级分组");
        }
        SchoolClass clazz = classMapper.findById(classId);
        if (clazz == null) {
            throw ValidationEx.field("studentId", id, "该学生的班级已被删除，无法确定分组");
        }

        CourseGroup group = ensureGroup(courseId, clazz);
        rejectWhenLockedIfConfigured(group);
        enrollment.checkAdd(courseId, List.of(id));
        scoresheetMapper.advanceRosterVersion(group.getGroupId());
        if (!insertMemberIfAbsent(courseId, student.getStudentId(), group, Action.JOINED)) {
            // 并发下另一个请求刚把他加进去：这是"已在课程中"，不是服务器错误
            throw ApiException.of(HttpStatus.CONFLICT, "ALREADY_MEMBER", "该学生已在本人课程中");
        }
        enrollment.clearTicket(courseId, student.getStudentId());
        enrollment.clearDeadlinesAfterAdmission(courseId, student.getStudentId());

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("studentId", student.getStudentId());
        body.put("sno", student.getSno());
        body.put("name", student.getName());
        body.put("groupId", group.getGroupId());
        body.put("joinedClassName", group.getClassNameSnapshot());
        return body;
    }

    /** EnrollmentService has locked the course and applicant, checked the seat, FIFO order,
     * class and scoresheet. Avoid repeating teacher-facing lookups inside that critical section. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void admitUnderLock(String courseId, String studentId, String classId, Action action) {
        CourseGroup group = groupMapper.findByCourseAndClass(courseId, classId);
        if (group == null) {
            SchoolClass clazz = classMapper.findById(classId);
            if (clazz == null) throw ApiException.of(HttpStatus.CONFLICT, "ENROLLMENT_BLOCKED", "请先联系教务确认所在班级");
            group = ensureGroup(courseId, clazz);
        } else {
            ensureScoresheet(courseId, group);
        }
        scoresheetMapper.advanceRosterVersion(group.getGroupId());
        if (!insertMemberIfAbsent(courseId, studentId, group, action)) {
            throw ApiException.of(HttpStatus.CONFLICT, "ALREADY_MEMBER", "该学生已在本课程中");
        }
        enrollment.clearDeadlinesAfterAdmission(courseId,studentId);
    }

    /** E5-4：移除成员。两道闸：有草稿成绩 → 先清空并暂存；成绩单已锁定 → 一律拒绝。 */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> removeMember(String teacherId, String courseId, String studentId, String expectedVersion) {
        enrollment.lock();
        departUnderLock(teacherId, courseId, studentId, expectedVersion);
        enrollment.afterRemoval(courseId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("removed", true);
        body.put("studentId", studentId);
        body.put("memberTotalAfter", memberMapper.countByCourse(courseId));
        return body;
    }

    /** Caller holds the campus lock and publishes the vacancy after settling both rosters. */
    @Transactional(propagation = Propagation.MANDATORY)
    public void departUnderLock(String teacherId, String courseId, String studentId, String expectedVersion) {
        courseService.requireOwnedCourseForWrite(teacherId, courseId);

        // Use the same order as membership creation. Once the sheet lock is held,
        // READ_COMMITTED ensures the check sees a draft saved while we waited.
        CourseMember member = memberMapper.find(courseId, studentId);
        if (member == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该成员不在本课程中");
        }

        history.verifyRemoval(courseId, studentId, expectedVersion, false);
        Scoresheet sheet = scoresheetMapper.findByGroupIdForUpdate(member.getGroupId());
        if (sheet == null || !courseId.equals(sheet.getCourseId())) throw GradeRoster.conflict();
        if ("CONFIRMED".equals(sheet.getStatus())) {
            CourseGroup group = groupMapper.findById(member.getGroupId());
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("scoresheet", sheet.getScoresheetId());
            details.put("className", group == null ? null : group.getClassNameSnapshot());
            throw ApiException.withDetails(HttpStatus.CONFLICT, "SHEET_LOCKED",
                    "该成员所在的成绩单已最终确认，不能移除", details);
        }

        scoresheetMapper.inspectRoster(sheet).requireComplete();
        MemberRow record = memberMapper.findRecord(courseId, studentId);
        if (record == null) throw GradeRoster.conflict();
        if (record.hasComponents()) {
            throw ApiException.of(HttpStatus.CONFLICT, "HAS_COMPONENTS",
                    "该成员已有分项成绩或考试状态，请先到分项计分核对并清空记录");
        }
        Object score = record.getScore();
        if (score != null) {
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("existingScore", score);
            throw ApiException.withDetails(HttpStatus.CONFLICT, "HAS_DRAFT_SCORE",
                    "该成员已有草稿成绩，请先清空并暂存", details);
        }

        memberMapper.deleteBlankScore(sheet.getScoresheetId(), studentId);
        memberMapper.delete(courseId, studentId);
        publication.removed(sheet.getScoresheetId(), studentId);

        // 移走最后一名成员后不残留空分组（P5-04）
        if (groupMapper.countMembers(member.getGroupId()) == 0) {
            scoresheetMapper.deleteByGroupId(member.getGroupId());
            groupMapper.deleteById(member.getGroupId());
        } else if (scoresheetMapper.advanceRosterVersion(member.getGroupId()) != 1) {
            throw GradeRoster.conflict();
        }

        history.record(Action.LEFT, courseId, studentId);
        enrollment.recordDeparture(courseId, member.getStudentId());
    }

    /** 取某成员在本课程里的分数（未录入返回 null）。 */
    /**
     * 分组不存在则新建（连同它的成绩单）。
     *
     * <p><b>幂等</b>：两个请求同时给同一门课加同一个班时，都会发现"分组不存在"并尝试插入，
     * 只有一个能成功，另一个会撞唯一键。这里捕获重复键后**重新读一次**返回，
     * 而不是把 500 抛给用户。
     */
    private CourseGroup ensureGroup(String courseId, SchoolClass clazz) {
        CourseGroup group = groupMapper.findByCourseAndClass(courseId, clazz.getClassId());
        if (group == null) {
            // 两种撞法要分开：同班分组已被并发建好（读回来即可）／生成的 group_id 撞号（换号重试）
            for (int attempt = 1; ; attempt++) {
                CourseGroup created = new CourseGroup();
                created.setGroupId(idGenerator.next("group", "grp_", 2));
                created.setCourseId(courseId);
                created.setClassId(clazz.getClassId());
                created.setClassNameSnapshot(clazz.getName());
                created.setCreatedAt(Times.now());
                try {
                    groupMapper.insert(created);
                    group = created;
                    break;
                } catch (DuplicateKeyException e) {
                    // 撞键说明别人先建好了分组。但**当前事务的快照看不到它**
                    //（MySQL REPEATABLE READ），所以必须用独立事务去读，并等它提交。
                    group = awaitCommittedGroup(courseId, clazz.getClassId());
                    if (group != null) {
                        break;
                    }
                    if (attempt >= 5) {
                        throw e;
                    }
                }
            }
        }
        ensureScoresheet(courseId, group);
        return group;
    }

    /** 在独立事务里轮询分组，最多等约 600ms（对方通常几十毫秒内就提交了）。 */
    private CourseGroup awaitCommittedGroup(String courseId, String classId) {
        for (int i = 0; i < 24; i++) {
            CourseGroup found = groupFinder.findCommitted(courseId, classId);
            if (found != null) {
                return found;
            }
            try {
                Thread.sleep(25);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                return null;
            }
        }
        return null;
    }

    /** 成绩单与分组 1:1，同样要幂等（并发时可能已被另一个请求建好）。 */
    private void ensureScoresheet(String courseId, CourseGroup group) {
        if (scoresheetMapper.findByGroupId(group.getGroupId()) != null) {
            return;
        }
        for (int attempt = 1; ; attempt++) {
            Scoresheet sheet = new Scoresheet();
            sheet.setScoresheetId(idGenerator.next("scoresheet", "sh_", 2));
            sheet.setCourseId(courseId);
            sheet.setGroupId(group.getGroupId());
            sheet.setStatus("DRAFT");
            sheet.setVersion(1);
            try {
                scoresheetMapper.insert(sheet);
                return;
            } catch (DuplicateKeyException e) {
                // 撞的是 uk_sheet_group（同一分组只能有一张成绩单），不是 sheet_id。
                // 外层事务的快照看不到别人刚提交的那张，所以用独立事务轮询。
                for (int i = 0; i < 24; i++) {
                    if (groupFinder.scoresheetExists(group.getGroupId())) {
                        return;
                    }
                    try {
                        Thread.sleep(25);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        break;
                    }
                }
                if (attempt >= 5) {
                    throw e;
                }
            }
        }
    }

    private void rejectWhenLockedIfConfigured(CourseGroup group) {
        if (!q04RejectWhenLocked) {
            return;
        }
        Scoresheet sheet = scoresheetMapper.findByGroupIdForUpdate(group.getGroupId());
        if (sheet != null && "CONFIRMED".equals(sheet.getStatus())) {
            throw ApiException.of(HttpStatus.CONFLICT, "SHEET_LOCKED",
                    "该班级成绩单已最终确认，不能再新增成员");
        }
    }

    /**
     * 加一个成员；**已经是成员就返回 false**（幂等）。
     *
     * <p>并发下两个请求可能都通过"是否已是成员"的预检，随后一个撞主键。
     * 捕获重复键并当作"已存在"，避免把 500 抛给用户。
     */
    private boolean insertMemberIfAbsent(String courseId, String studentId, CourseGroup group, Action action) {
        CourseMember row = new CourseMember();
        row.setCourseId(courseId);
        row.setStudentId(studentId);
        row.setGroupId(group.getGroupId());
        row.setJoinedClassId(group.getClassId());
        row.setJoinedClassName(group.getClassNameSnapshot());
        row.setJoinedAt(Times.now());
        try {
            memberMapper.insert(row);
        } catch (DuplicateKeyException e) {
            return false;
        }
        history.record(action, courseId, studentId);
        return true;
    }
}
