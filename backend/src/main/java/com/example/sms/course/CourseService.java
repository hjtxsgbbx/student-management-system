package com.example.sms.course;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.common.ApiException;
import com.example.sms.common.IdGenerator;
import com.example.sms.common.SearchPattern;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.dto.CourseItem;
import com.example.sms.course.dto.CourseStats;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.course.dto.EditCourseRequest;
import com.example.sms.domain.Course;
import com.example.sms.domain.CourseListRow;
import com.example.sms.mapper.CourseMapper;
import com.example.sms.mapper.TeacherMapper;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** P3「我的课程」：只列本人创建的课程（BR02），统计口径在 SQL 里按 BR13 算。 */
@Service
public class CourseService {

    private static final Pattern CODE_PATTERN = Pattern.compile("^[A-Z0-9-]{2,20}$");

    private final JdbcTemplate db;
    private final CourseMapper courseMapper;
    private final TeacherMapper teacherMapper;
    private final IdGenerator idGenerator;
    private final TeachingPolicy teachingPolicy;

    public CourseService(JdbcTemplate db, CourseMapper courseMapper, TeacherMapper teacherMapper,
                         IdGenerator idGenerator, TeachingPolicy teachingPolicy) {
        this.db = db;
        this.courseMapper = courseMapper;
        this.teacherMapper = teacherMapper;
        this.idGenerator = idGenerator;
        this.teachingPolicy = teachingPolicy;
    }

    public Course requireOwnedCourseForWrite(String teacherId, String courseId) {
        courseMapper.lockById(courseId);
        return requireOwnedCourse(teacherId, courseId);
    }

    @Transactional(readOnly = true)
    public List<CourseItem> list(String teacherId, String q) {
        return courseMapper.findByOwner(teacherId, SearchPattern.literal(blankToNull(q)),
                        teachingPolicy.coreTeaching()).stream()
                .map(CourseService::toItem)
                .toList();
    }

    /** A corrected public code may differ from every internal section code. */
    public boolean codeInUse(String code) {
        return courseMapper.findByCode(code) != null || db.queryForObject(
                "SELECT COUNT(*) FROM campus_offering WHERE subject_code=?", Integer.class, code) > 0;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public CourseItem create(String teacherId, CreateCourseRequest request) {
        db.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE", Integer.class);
        db.queryForObject("SELECT teacher_id FROM teacher WHERE teacher_id=? FOR UPDATE", String.class, teacherId);
        if (db.queryForObject("SELECT COUNT(*) FROM campus_hold WHERE teacher_id=?",Integer.class,teacherId) > 0)
            throw com.example.sms.auth.AuthContext.forbidden();
        String code = request.code() == null ? "" : request.code().trim();
        String name = request.name();

        if (!CODE_PATTERN.matcher(code).matches()) {
            throw ValidationEx.field("code", code, "课程代码需为 2—20 位大写字母、数字或短横线");
        }
        if (name.isEmpty()) {
            throw ValidationEx.field("name", request.name(), "课程名称不能为空（去首尾空格后判断）");
        }
        if (CourseName.tooLong(name)) {
            throw ValidationEx.field("name", name, "课程名称最长 " + CourseName.MAX_CODE_POINTS + " 个字符");
        }
        if (codeInUse(code)) {
            throw ValidationEx.field("code", code, "该课程代码已被使用");
        }

        Course row = new Course();
        row.setCode(code);
        row.setName(name);
        if (request.coverKey() != null) row.setCoverKey(CoverCatalog.validate(request.coverKey()));
        row.setOwnerTeacherId(teacherId);
        row.setCreatedAt(Times.now());

        // ID 是「读最大值 + 1」，并发下两个请求会算出同一个号 → 撞主键。
        // 处理：撞号就换个号重试；如果其实是「代码被并发占用」，给出友好的 400。
        for (int attempt = 1; ; attempt++) {
            row.setCourseId(idGenerator.next("course", "crs_", 2));
            try {
                courseMapper.insert(row);
                break;
            } catch (DuplicateKeyException e) {
                if (courseMapper.findByCode(code) != null) {
                    throw ValidationEx.field("code", code, "该课程代码已被使用");
                }
                if (attempt >= 5) {
                    throw e;
                }
            }
        }

        return new CourseItem(row.getCourseId(), row.getCode(), row.getName(), teacherId,
                teacherMapper.findNameById(teacherId), Times.of(row.getCreatedAt()),
                new CourseStats(0, 0, 0), row.getCoverKey(), 0, null, row.getCode());
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public CourseItem edit(CurrentUser actor, String courseId, EditCourseRequest request) {
        db.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE", Integer.class);
        Course row = requireOwnedCourseForWrite(actor.userId(), courseId);
        teachingPolicy.requireIdentityEdit();
        if (db.queryForObject("SELECT COUNT(*) FROM campus_offering WHERE course_id=?", Integer.class, courseId) > 0)
            throw ApiException.of(HttpStatus.CONFLICT, "ALREADY_OFFERED", "已归入学期，请联系教务员修改开课信息");
        if (!row.getCode().equals(request.expectedCode()) || !row.getName().equals(request.expectedName()))
            throw ApiException.of(HttpStatus.CONFLICT, "COURSE_CHANGED", "课程信息已变化，请刷新后再修改");
        requireNoHistory(courseId);
        String name = request.name();
        if (!row.getCode().equals(request.code()) && codeInUse(request.code()))
            throw ValidationEx.field("code", request.code(), "该课程代码已被使用");
        try {
            db.update("UPDATE course SET code=?, name=? WHERE course_id=?", request.code(), name, courseId);
        } catch (DuplicateKeyException duplicate) {
            throw ValidationEx.field("code", request.code(), "该课程代码已被使用");
        }
        db.update("INSERT INTO campus_log(event_id,actor,action_name,details,created_at) VALUES (?,?,?,?,?)",
                UUID.randomUUID().toString().replace("-", ""), actor.name()+" · "+actor.userId(), "修改未归档课程",
                courseId+" · "+row.getCode()+" "+row.getName()+" → "+request.code()+" "+name, Times.now());
        return toItem(courseMapper.findStatById(courseId, teachingPolicy.coreTeaching()));
    }

    /** Called with the campus and course locks, including when correcting an offering. */
    public void requireNoHistory(String courseId) {
        if (db.queryForObject("""
                SELECT (SELECT COUNT(*) FROM course_member WHERE course_id=?) +
                       (SELECT COUNT(*) FROM scoresheet WHERE course_id=?) +
                       (SELECT COUNT(*) FROM grade_audit_event WHERE course_id=?) +
                       (SELECT COUNT(*) FROM campus_waitlist WHERE course_id=?) +
                       (SELECT COUNT(*) FROM campus_session WHERE course_id=?) +
                       (SELECT COUNT(*) FROM academic_lottery WHERE course_id=?) +
                       (SELECT COUNT(*) FROM academic_request WHERE course_id=? AND open_key IS NOT NULL)
                """, Integer.class, courseId, courseId, courseId, courseId, courseId,courseId,courseId) > 0)
            throw ApiException.of(HttpStatus.CONFLICT, "COURSE_HISTORY",
                    "课程已有成员、候补、课表或成绩记录，请保留原课程名称和代码");
    }

    @Transactional
    public Map<String, Object> updateCover(String teacherId, String courseId, String key, int revision) {
        CoverCatalog.validate(key);
        requireOwnedCourseForWrite(teacherId, courseId);
        int changed = db.update("""
                UPDATE course SET cover_key=?, cover_revision=cover_revision+1
                WHERE course_id=? AND owner_teacher_id=? AND cover_revision=?
                """, key, courseId, teacherId, revision);
        if (changed != 1) {
            throw ApiException.of(HttpStatus.CONFLICT, "COVER_CHANGED", "封面已被修改，请重新加载后再选择");
        }
        return Map.of("coverKey", key, "coverRevision", revision + 1);
    }

    /** 删除课程：成员数不为 0 一律拒绝（BR06），「还没录成绩」不构成删除理由。 */
    @Transactional
    public void delete(String teacherId, String courseId) {
        db.queryForObject("SELECT id FROM campus_mutex WHERE id=1 FOR UPDATE", Integer.class);
        Course course = requireOwnedCourseForWrite(teacherId, courseId);
        if (db.queryForObject("""
                SELECT (SELECT COUNT(*) FROM campus_session WHERE course_id=?) +
                       (SELECT COUNT(*) FROM campus_waitlist WHERE course_id=?) +
                       (SELECT COUNT(*) FROM campus_offering WHERE course_id=?)
                """, Integer.class, courseId,courseId,courseId) > 0 && courseMapper.countMembers(courseId) == 0) {
            throw ApiException.of(HttpStatus.CONFLICT,"SCHEDULE_EXISTS","已关联开课、课表或候补记录，请保留课程历史");
        }

        int members = courseMapper.countMembers(courseId);
        if (members > 0) {
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("courseId", course.getCourseId());
            relation.put("code", course.getCode());
            relation.put("memberCount", members);
            relation.put("membersWithDraftScore", courseMapper.countMembersWithDraftScore(courseId));
            relation.put("scoreRecordCount", courseMapper.countScores(courseId));

            throw ApiException.withDetails(HttpStatus.CONFLICT, "HAS_MEMBERS",
                    "课程仍有 " + members + " 名成员，无法删除", Map.of("relation", relation));
        }
        // 条件删除是真正的闸门：预检只是给用户一个友好提示，两者中间仍有窗口。
        int deleted = courseMapper.deleteIfEmpty(courseId);
        if (deleted == 0) {
            Course still = courseMapper.findById(courseId);
            if (still == null) {
                throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该课程已被删除");
            }
            int now = courseMapper.countMembers(courseId);
            Map<String, Object> relation = new LinkedHashMap<>();
            relation.put("courseId", still.getCourseId());
            relation.put("code", still.getCode());
            relation.put("memberCount", now);
            relation.put("membersWithDraftScore", courseMapper.countMembersWithDraftScore(courseId));
            relation.put("scoreRecordCount", courseMapper.countScores(courseId));
            throw ApiException.withDetails(HttpStatus.CONFLICT, "HAS_MEMBERS",
                    "课程仍有 " + now + " 名成员，无法删除", Map.of("relation", relation));
        }
    }

    /**
     * 取本人课程；不存在 404，属于他人 403（且响应体不含任何课程数据）。
     */
    @Transactional(readOnly = true)
    public Course requireOwnedCourse(String teacherId, String courseId) {
        Course course = courseMapper.findById(courseId);
        if (course == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该课程已被删除");
        }
        if (!course.getOwnerTeacherId().equals(teacherId)) {
            throw AuthContext.forbidden();
        }
        return course;
    }

    private static CourseItem toItem(CourseListRow row) {
        return new CourseItem(row.getCourseId(), row.getCode(), row.getName(),
                row.getOwnerTeacherId(), row.getOwnerName(), Times.of(row.getCreatedAt()),
                new CourseStats(intOf(row.getTotalStudents()), intOf(row.getNotRecorded()),
                        intOf(row.getFailed())), row.getCoverKey(), row.getCoverRevision(), row.getTermTitle(), row.getSectionCode());
    }

    private static int intOf(Integer value) {
        return value == null ? 0 : value;
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.trim();
    }
}
