package com.example.sms.gradebook;

import com.example.sms.audit.FeedbackSnapshot;
import com.example.sms.audit.GradeAuditRecorder;
import com.example.sms.common.ApiException;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseService;
import com.example.sms.course.TeachingPolicy;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import com.example.sms.mapper.GradebookMapper;
import com.example.sms.mapper.ScoreMapper;
import com.example.sms.mapper.ScoresheetMapper;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import com.example.sms.common.LiveUpdates;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

@Service
public class GradebookService {
    private final LiveUpdates live;
    private final GradebookMapper book;
    private final TeachingPolicy teachingPolicy;
    private final CourseService courses;
    private final ScoresheetMapper sheets;
    private final ScoreMapper scores;
    private final GradeAuditRecorder audit;
    private final org.springframework.jdbc.core.JdbcTemplate db;

    public GradebookService(GradebookMapper book, CourseService courses, ScoresheetMapper sheets,
                            ScoreMapper scores, GradeAuditRecorder audit, org.springframework.jdbc.core.JdbcTemplate db,
                            LiveUpdates live, TeachingPolicy teachingPolicy) {
        this.teachingPolicy = teachingPolicy;
        this.db=db;
        this.live=live;
        this.book = book;
        this.courses = courses;
        this.sheets = sheets;
        this.scores = scores;
        this.audit = audit;
    }

    @Transactional(readOnly = true)
    public List<GroupSummary> board(String teacher) { return book.findGroups(teacher, teachingPolicy.coreTeaching()); }

    private Scoresheet publishedSheet(String teacher, String courseId, String groupId) {
        return publishedSheet(teacher, courseId, groupId, false);
    }

    private Scoresheet publishedSheet(String teacher, String courseId, String groupId, boolean forWrite) {
        if (forWrite) courses.requireOwnedCourseForWrite(teacher, courseId);
        else courses.requireOwnedCourse(teacher, courseId);
        Scoresheet sheet = forWrite ? sheets.findByGroupIdForUpdate(groupId) : sheets.findByGroupId(groupId);
        if (sheet == null || !courseId.equals(sheet.getCourseId())) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该课程没有这张成绩单");
        }
        if (!"CONFIRMED".equals(sheet.getStatus())) {
            throw ApiException.of(HttpStatus.CONFLICT, "NOT_PUBLISHED", "该班成绩尚未公布");
        }
        return sheet;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public int feedback(String teacher, String courseId, String groupId, String studentId, String note, Integer version) {
        Scoresheet sheet = publishedSheet(teacher, courseId, groupId, true);
        if (book.countPublishedMember(sheet.getScoresheetId(), studentId) != 1) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该生没有本班已公布成绩");
        }
        String text = note == null ? "" : note.strip();
        if (text.isEmpty() || text.length() > 240) throw ValidationEx.field("note", null, "评语需在 1 至 240 个字符内");
        if (version == null || version < 0) throw ValidationEx.field("version", version, "请提供当前评语版本");
        FeedbackSnapshot before = audit.feedbackBefore(teacher, sheet, studentId);
        if (version != (before == null ? 0 : before.version())) throw stale();
        try {
            if (version == 0) book.insertNote(sheet.getScoresheetId(), studentId, text);
            else if (book.reviseNote(sheet.getScoresheetId(), studentId, text, version) == 0) throw stale();
        } catch (DuplicateKeyException ex) { throw stale(); }
        audit.feedbackChanged(teacher, sheet, studentId, before, text, Times.now());
        live.grade("STUDENT",studentId);
        live.grade("TEACHER",teacher);
        return version + 1;
    }

    private static ApiException stale() {
        return ApiException.of(HttpStatus.CONFLICT, "STALE_FEEDBACK", "评语已在另一窗口更新。请核对最新评语后再提交。");
    }

    @Transactional(readOnly = true)
    public byte[] export(String teacher, String courseId, String groupId) {
        var sheet = publishedSheet(teacher, courseId, groupId);
        var attempts = new java.util.HashMap<String,String>();
        db.query("""
                SELECT student_id,kind FROM result_change WHERE scoresheet_id=? AND status='APPROVED'
                    AND kind IN ('MAKEUP','RETAKE','DEFERRED_EXAM') ORDER BY applied_version
                """,rs->{ attempts.put(rs.getString(1),switch (rs.getString(2)) {
                    case "DEFERRED_EXAM" -> "缓考";
                    case "MAKEUP" -> "补考";
                    default -> "重修";
                }); },sheet.getScoresheetId());
        StringBuilder csv = new StringBuilder("\uFEFF课程编号,分组编号,学号,姓名,已公布分数,状态\r\n");
        for (ScoreRow row : scores.findAllByGroup(groupId)) {
            if (row.getScore() == null && row.getExamState() == null) continue;
            String state = row.getScore() != null
                    ? (row.getScore().intValue() < 60 ? "不及格" : "及格")
                    : ("ABSENT".equals(row.getExamState()) ? "缺考" : "缓考");
            if (attempts.containsKey(row.getStudentId())) state+="（"+attempts.get(row.getStudentId())+"）";
            csv.append(field(courseId)).append(',').append(field(groupId)).append(',')
                    .append(field(row.getSno())).append(',').append(field(row.getName())).append(',')
                    .append(row.getScore() == null ? "" : row.getScore().toPlainString())
                    .append(',').append(state).append("\r\n");
        }
        return csv.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static String field(String value) {
        String stripped = value.stripLeading();
        if ((!stripped.isEmpty() && "=+-@＝＋－＠".indexOf(stripped.charAt(0)) >= 0)
                || value.startsWith("\t") || value.startsWith("\r") || value.startsWith("\n")) value = "'" + value;
        return "\"" + value.replace("\"", "\"\"") + "\"";
    }
}
