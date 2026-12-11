package com.example.sms.audit;

import com.example.sms.auth.AuthContext;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseService;
import com.example.sms.mapper.GradeAuditMapper;
import java.util.Locale;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class GradeAuditService {
    private static final int DEFAULT_PAGE_SIZE = 20;
    private static final int MAX_PAGE_SIZE = 100;
    private final GradeAuditMapper audits;
    private final CourseService courses;

    public GradeAuditService(GradeAuditMapper audits, CourseService courses) {
        this.audits = audits;
        this.courses = courses;
    }

    @Transactional(readOnly = true)
    public GradeAuditPage list(String courseId, String action, String q, Integer page, Integer pageSize) {
        String teacherId = AuthContext.requireTeacher().userId();
        String course = trimmed(courseId);
        if (course != null) courses.requireOwnedCourse(teacherId, course);
        String kind = trimmed(action);
        if (kind != null) {
            kind = kind.toUpperCase(Locale.ROOT);
            try {
                GradeAuditAction.valueOf(kind);
            } catch (IllegalArgumentException ex) {
                throw ValidationEx.field("action", action, "请选择有效的审计动作");
            }
        }
        String query = trimmed(q);
        if (query != null) query = query.replace("!", "!!").replace("%", "!%").replace("_", "!_");
        int size = pageSize == null || pageSize < 1 ? DEFAULT_PAGE_SIZE : Math.min(pageSize, MAX_PAGE_SIZE);
        long total = audits.countOwned(teacherId, course, kind, query);
        long maxPage = total == 0 ? 1 : (total - 1) / size + 1;
        int currentPage = (int) Math.min(page == null || page < 1 ? 1 : page, maxPage);
        long offset = (long) (currentPage - 1) * size;
        var items = audits.findOwned(teacherId, course, kind, query, size, offset).stream()
                .map(GradeAuditItem::from).toList();
        return new GradeAuditPage(items, total, currentPage, size);
    }

    private static String trimmed(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }
}
