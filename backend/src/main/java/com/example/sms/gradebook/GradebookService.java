package com.example.sms.gradebook;

import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseService;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import com.example.sms.mapper.GradebookMapper;
import com.example.sms.mapper.ScoreMapper;
import com.example.sms.mapper.ScoresheetMapper;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class GradebookService {
    private final GradebookMapper book;
    private final CourseService courses;
    private final ScoresheetMapper sheets;
    private final ScoreMapper scores;

    public GradebookService(GradebookMapper book, CourseService courses, ScoresheetMapper sheets, ScoreMapper scores) {
        this.book = book;
        this.courses = courses;
        this.sheets = sheets;
        this.scores = scores;
    }

    @Transactional(readOnly = true)
    public List<GroupSummary> board(String teacher) { return book.findGroups(teacher); }

    private Scoresheet publishedSheet(String teacher, String courseId, String groupId) {
        courses.requireOwnedCourse(teacher, courseId);
        Scoresheet sheet = sheets.findByGroupId(groupId);
        if (sheet == null || !courseId.equals(sheet.getCourseId())) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该课程没有这张成绩单");
        }
        if (!"CONFIRMED".equals(sheet.getStatus())) {
            throw ApiException.of(HttpStatus.CONFLICT, "NOT_PUBLISHED", "该班成绩尚未公布");
        }
        return sheet;
    }

    @Transactional
    public int feedback(String teacher, String courseId, String groupId, String studentId, String note, Integer version) {
        Scoresheet sheet = publishedSheet(teacher, courseId, groupId);
        if (book.countPublishedMember(sheet.getScoresheetId(), studentId) != 1) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该生没有本班已公布成绩");
        }
        String text = note == null ? "" : note.strip();
        if (text.isEmpty() || text.length() > 240) throw ValidationEx.field("note", null, "评语需在 1 至 240 个字符内");
        if (version == null || version < 0) throw ValidationEx.field("version", version, "请提供当前评语版本");
        try {
            if (version == 0) book.insertNote(sheet.getScoresheetId(), studentId, text);
            else if (book.reviseNote(sheet.getScoresheetId(), studentId, text, version) == 0) throw stale();
        } catch (DuplicateKeyException ex) { throw stale(); }
        return version + 1;
    }

    private static ApiException stale() {
        return ApiException.of(HttpStatus.CONFLICT, "STALE_FEEDBACK", "评语已在另一窗口更新。请核对最新评语后再提交。");
    }

    @Transactional(readOnly = true)
    public byte[] export(String teacher, String courseId, String groupId) {
        publishedSheet(teacher, courseId, groupId);
        StringBuilder csv = new StringBuilder("\uFEFF课程编号,分组编号,学号,姓名,已公布分数\r\n");
        for (ScoreRow row : scores.findAllByGroup(groupId)) {
            if (row.getScore() == null) continue; // A member added after confirmation may not have a published grade.
            csv.append(field(courseId)).append(',').append(field(groupId)).append(',')
                    .append(field(row.getSno())).append(',').append(field(row.getName())).append(',')
                    .append(row.getScore().toPlainString()).append("\r\n");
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
