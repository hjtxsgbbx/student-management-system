package com.example.sms.student;

import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.domain.Student;
import com.example.sms.domain.StudentCourseRow;
import com.example.sms.mapper.StudentMapper;
import com.example.sms.student.dto.StudentCourseItem;
import com.example.sms.student.dto.StudentSelfResponse;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * P6「我的课程与成绩」：E6-1 / E6-2。
 *
 * <p>三组状态不可合并（设计稿 stateSemantics）：
 * 未公布 ≠ 未通过 ≠ 无课程。学生侧不存在「未录入」这个概念。
 */
@Service
public class StudentSelfService {

    private static final BigDecimal PASS_LINE = new BigDecimal("60.0");

    private final StudentMapper studentMapper;

    public StudentSelfService(StudentMapper studentMapper) {
        this.studentMapper = studentMapper;
    }

    /** E6-1：本人身份与<b>当前</b>归属班级。 */
    @Transactional(readOnly = true)
    public StudentSelfResponse me(String studentId) {
        Student student = studentMapper.findById(studentId);
        if (student == null) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该学生不存在");
        }
        boolean noClass = student.getClassId() == null;
        return new StudentSelfResponse(student.getStudentId(), student.getSno(), student.getName(),
                student.getClassId(), student.getClassName(),
                noClass ? "未分班" : null,
                null);
    }

    /**
     * E6-2：本人已加入的全部课程与成绩／通过状态，支持按状态筛选。
     *
     * <p>未公布的成绩单，服务端连草稿分数都不下发（BR11／BR15）。
     */
    @Transactional(readOnly = true)
    public Map<String, Object> courses(String studentId, String status, boolean includeProfile) {
        List<StudentCourseRow> rows = studentMapper.findCoursesOfStudent(studentId);

        List<StudentCourseItem> all = new ArrayList<>();
        for (StudentCourseRow row : rows) {
            boolean confirmed = "CONFIRMED".equals(row.getSheetStatus());
            boolean published = confirmed && row.getScore() != null;

            if (confirmed && row.getScore() == null && row.getExamState() != null) {
                String state = row.getExamState();
                all.add(new StudentCourseItem(row.getCourseId(), row.getCode(), row.getName(), row.getCoverKey(),
                        row.getTermTitle(), "PUBLISHED", null, null, "ABSENT".equals(state) ? "缺考" : "缓考", null, null, state,
                        Times.of(row.getConfirmedAt())));
                continue;
            }
            if (!published) {
                all.add(new StudentCourseItem(row.getCourseId(), row.getCode(), row.getName(), row.getCoverKey(),
                        row.getTermTitle(), "UNPUBLISHED", null, null, "未公布", Boolean.TRUE, null, null, null));
                continue;
            }

            boolean passed = row.getScore().compareTo(PASS_LINE) >= 0;
            all.add(new StudentCourseItem(row.getCourseId(), row.getCode(), row.getName(), row.getCoverKey(),
                    row.getTermTitle(), "PUBLISHED", row.getScore(), passed ? "PASSED" : "FAILED",
                    passed ? "已通过" : "未通过", null, row.getFeedback(), null, Times.of(row.getConfirmedAt())));
        }

        String filter = status == null || status.isBlank() ? null : status.trim().toUpperCase();
        List<StudentCourseItem> items = all;
        if (filter != null) {
            items = all.stream().filter(item -> filter.equals(item.passStatus())
                            || filter.equals(item.examState())
                            || "UNPUBLISHED".equals(filter) && "UNPUBLISHED".equals(item.publishStatus()))
                    .toList();
        }

        Map<String, Object> body = new LinkedHashMap<>();
        // The client can check the owner even when the course list is empty.
        body.put("studentId", studentId);
        if (includeProfile) body.put("profile", me(studentId));
        body.put("total", items.size());
        if (filter != null) {
            body.put("filter", filter);
            body.put("matchedOf", all.size());
        }
        body.put("passLine", PASS_LINE);
        body.put("items", items);
        return body;
    }
}
