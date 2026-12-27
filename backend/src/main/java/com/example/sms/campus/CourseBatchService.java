package com.example.sms.campus;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.campus.CourseBatchController.Batch;
import com.example.sms.campus.CourseBatchController.Row;
import com.example.sms.common.ApiException;
import com.example.sms.common.Role;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseName;
import com.example.sms.course.CourseService;
import com.example.sms.course.dto.CreateCourseRequest;
import com.example.sms.schedule.EnrollmentGuard;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** A batch targets one teacher. Only the office may assign a term or copy an offering. */
@Service
public class CourseBatchService {
    private static final Pattern CODE = Pattern.compile("[A-Z0-9-]{2,20}");
    private static final Pattern CREDITS = Pattern.compile("(?:[0-9]{1,3}(?:[.][0-9])?|[.][0-9])");
    private static final Pattern CAPACITY = Pattern.compile("[0-9]{1,4}");
    private static final String SOURCE = """
            SELECT o.course_id,o.term_id,o.subject_code,c.name,o.credits,o.capacity,o.revision,t.name
            FROM campus_offering o JOIN course c ON c.course_id=o.course_id
            JOIN teacher t ON t.teacher_id=c.owner_teacher_id
            """;
    private final JdbcTemplate db;
    private final EnrollmentGuard guard;
    private final CourseService courses;
    private final CampusOffice office;

    public CourseBatchService(JdbcTemplate db, EnrollmentGuard guard, CourseService courses, CampusOffice office) {
        this.db = db;
        this.guard = guard;
        this.courses = courses;
        this.office = office;
    }

    record Source(String courseId, String termId, String code, String name, BigDecimal credits,
                  int capacity, int revision, String teacher) {}
    record Review(int row, String code, String name, BigDecimal credits, Integer capacity, List<String> errors) {}
    record Result(List<Review> rows, int errorCount, List<String> courseIds) {}

    private List<Source> readSources(String clause, Object... params) {
        return db.query(SOURCE + clause, (rs, i) -> new Source(rs.getString(1), rs.getString(2),
                rs.getString(3), rs.getString(4), rs.getBigDecimal(5), rs.getInt(6),
                rs.getInt(7), rs.getString(8)), params);
    }

    @Transactional(readOnly = true)
    public Map<String, Object> sources(String termId, int page, int size) {
        int total = db.queryForObject("SELECT COUNT(*) FROM campus_offering WHERE term_id=?", Integer.class, termId);
        var window = PageWindow.of(page, size, total);
        return Map.of("window", window, "items", readSources(
                "WHERE o.term_id=? ORDER BY o.subject_code,o.course_id LIMIT ? OFFSET ?",
                termId, size, window.offset()));
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Result process(CurrentUser actor, Batch batch, boolean commit) {
        boolean admin = actor.role() == Role.ADMIN;
        if (!admin && (actor.role() != Role.TEACHER || batch.teacherId() != null || batch.termId() != null
                || batch.addOpensOn() != null || batch.addClosesOn() != null || batch.dropClosesOn() != null))
            throw AuthContext.forbidden();
        if (batch.rows() == null || batch.rows().isEmpty() || batch.rows().size() > 100)
            throw ValidationEx.field("rows", null, "每批请提交 1 至 100 门课程");
        if (admin && (invalidId(batch.teacherId()) || invalidId(batch.termId())))
            throw ValidationEx.field("batch", null, "请选择目标学期和授课教师");

        // Commit validates again after acquiring the same lock used by single-course writes.
        if (commit) guard.lock();
        var rows = new ArrayList<Review>();
        var byCode = new LinkedHashMap<String, List<Review>>();
        for (Row input : batch.rows()) {
            Review row = inspect(batch, input, rows.size() + 1, admin);
            rows.add(row);
            if (CODE.matcher(row.code()).matches())
                byCode.computeIfAbsent(row.code(), key -> new ArrayList<>()).add(row);
        }
        for (var group : byCode.values()) {
            if (group.size() < 2) continue;
            Review first = group.get(0);
            if (!admin || !office.allowsParallelSections())
                group.forEach(r -> r.errors().add("本批次课程代码重复"));
            else if (group.stream().anyMatch(r -> !r.name().equals(first.name()) || r.credits() == null
                    || first.credits() == null || r.credits().compareTo(first.credits()) != 0))
                group.forEach(r -> r.errors().add("同科平行班须使用相同名称和学分"));
        }
        int errors = (int) rows.stream().filter(r -> !r.errors().isEmpty()).count();
        if (!commit) return new Result(rows, errors, List.of());
        if (errors > 0)
            throw ApiException.withDetails(HttpStatus.BAD_REQUEST, "INVALID_COURSE_BATCH",
                    "请修正错误后重新预览，本批未创建课程",
                    Map.of("rows", rows, "errorCount", errors, "partialSave", false));

        var ids = new ArrayList<String>();
        for (Review row : rows) {
            if (admin) ids.add(office.offer(actor, offering(batch, row)));
            else ids.add(courses.create(actor.userId(), new CreateCourseRequest(row.code(), row.name(), null)).courseId());
        }
        return new Result(rows, 0, ids);
    }

    private Review inspect(Batch batch, Row input, int index, boolean admin) {
        List<String> errors = new ArrayList<>();
        if (input == null)
            return new Review(index, "", "", null, null, List.of("课程行为空"));
        if (!admin && (input.sourceId() != null || input.credits() != null || input.capacity() != null
                || input.revision() != null)) throw AuthContext.forbidden();
        String code = text(input.code()), name = CourseName.trim(input.name());
        BigDecimal credits = null;
        Integer capacity = null;
        if (input.sourceId() != null) {
            var source = invalidId(input.sourceId()) ? null :
                    readSources("WHERE o.course_id=?", input.sourceId()).stream().findFirst().orElse(null);
            if (source == null)
                return new Review(index, "", "", null, null, List.of("参考课程不存在或尚未归入学期"));
            if (source.termId().equalsIgnoreCase(batch.termId())) errors.add("跨学期复制须选择其他学期的课程");
            if (input.revision() == null || input.revision() != source.revision())
                errors.add("参考课程已变化，请重新选择");
            code = source.code();
            name = CourseName.trim(source.name());
            credits = source.credits();
            capacity = source.capacity();
        } else if (admin) {
            String points = text(input.credits()), seats = text(input.capacity());
            if (CREDITS.matcher(points).matches()) credits = new BigDecimal(points);
            if (CAPACITY.matcher(seats).matches()) capacity = Integer.valueOf(seats);
        }
        if (admin) {
            if (credits == null || credits.signum() <= 0 || credits.compareTo(BigDecimal.valueOf(9999, 1)) > 0
                    || credits.stripTrailingZeros().scale() > 1) errors.add("学分须为 0.1 至 999.9，最多一位小数");
            if (capacity == null || capacity < 1 || capacity > 5000) errors.add("容量须为 1 至 5000 的整数");
        }
        if (!CODE.matcher(code).matches()) errors.add("课程代码须为 2 至 20 位大写字母、数字或短横线");
        else if (!admin && courses.codeInUse(code)) errors.add("该课程代码已被使用");
        if (name.isBlank() || CourseName.tooLong(name)) errors.add("课程名称须为 1 至 100 个字符");
        var row = new Review(index, code, name, credits, capacity, errors);
        if (admin && errors.isEmpty()) {
            try {
                office.validateNewOffering(offering(batch, row));
            } catch (ApiException invalid) {
                errors.add(invalid.getMessage());
            }
        }
        return row;
    }

    // existingId must always be null. Archiving an original would retain its roster and grades.
    private static CampusController.Offering offering(Batch batch, Review row) {
        return new CampusController.Offering(batch.termId(), batch.teacherId(), row.code(), row.name(),
                row.capacity(), row.credits(), null, null, batch.addOpensOn(), batch.addClosesOn(), batch.dropClosesOn());
    }

    private static boolean invalidId(String id) {
        return id == null || id.isBlank() || id.length() > 32 || !id.equals(id.strip());
    }

    private static String text(String value) {
        return value == null ? "" : value.strip();
    }
}
