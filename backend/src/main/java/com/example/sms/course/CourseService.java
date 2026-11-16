package com.example.sms.course;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.ApiException;
import com.example.sms.common.IdGenerator;
import com.example.sms.common.Ids;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.dto.CourseItem;
import com.example.sms.course.dto.CourseStats;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.domain.Course;
import com.example.sms.domain.CourseListRow;
import com.example.sms.mapper.CourseMapper;
import com.example.sms.mapper.TeacherMapper;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** P3「我的课程」：只列本人创建的课程（BR02），统计口径在 SQL 里按 BR13 算。 */
@Service
public class CourseService {

    private static final Pattern CODE_PATTERN = Pattern.compile("^[A-Z0-9-]{2,20}$");
    private static final int NAME_MAX = 100;

    private final CourseMapper courseMapper;
    private final TeacherMapper teacherMapper;
    private final IdGenerator idGenerator;

    public CourseService(CourseMapper courseMapper, TeacherMapper teacherMapper,
                         IdGenerator idGenerator) {
        this.courseMapper = courseMapper;
        this.teacherMapper = teacherMapper;
        this.idGenerator = idGenerator;
    }

    @Transactional(readOnly = true)
    public List<CourseItem> list(String teacherId, String q) {
        return courseMapper.findByOwner(teacherId, blankToNull(q)).stream()
                .map(CourseService::toItem)
                .toList();
    }

    @Transactional
    public CourseItem create(String teacherId, CreateCourseRequest request) {
        String code = request.code() == null ? "" : request.code().trim();
        String name = request.name() == null ? "" : request.name().trim();

        if (!CODE_PATTERN.matcher(code).matches()) {
            throw ValidationEx.field("code", code, "课程代码需为 2—20 位大写字母、数字或短横线");
        }
        if (name.isEmpty()) {
            throw ValidationEx.field("name", request.name(), "课程名称不能为空（去首尾空格后判断）");
        }
        if (name.length() > NAME_MAX) {
            throw ValidationEx.field("name", name, "课程名称最长 " + NAME_MAX + " 个字符");
        }
        if (courseMapper.findByCode(code) != null) {
            throw ValidationEx.field("code", code, "该课程代码已被使用");
        }

        Course row = new Course();
        row.setCode(code);
        row.setName(name);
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
                new CourseStats(0, 0, 0));
    }

    /** 删除课程：成员数不为 0 一律拒绝（BR06），「还没录成绩」不构成删除理由。 */
    @Transactional
    public void delete(String teacherId, String courseId) {
        Course course = requireOwnedCourse(teacherId, courseId);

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
                        intOf(row.getFailed())));
    }

    private static int intOf(Integer value) {
        return value == null ? 0 : value;
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.trim();
    }
}
