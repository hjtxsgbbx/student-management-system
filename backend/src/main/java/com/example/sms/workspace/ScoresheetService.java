package com.example.sms.workspace;

import com.example.sms.audit.GradeAuditRecorder;
import com.example.sms.common.ApiException;
import com.example.sms.common.FieldErrors;
import com.example.sms.common.Times;
import com.example.sms.common.ValidationEx;
import com.example.sms.course.CourseService;
import com.example.sms.course.TeachingPolicy;
import com.example.sms.domain.CourseGroup;
import com.example.sms.domain.CourseListRow;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import com.example.sms.mapper.CourseGroupMapper;
import com.example.sms.mapper.CourseMapper;
import com.example.sms.mapper.ScoreMapper;
import com.example.sms.mapper.ScoresheetMapper;
import com.example.sms.workspace.dto.SaveScoresRequest;
import com.example.sms.workspace.dto.ScoreCell;
import com.example.sms.workspace.dto.ScoreInput;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.http.HttpStatus;
import com.example.sms.results.ResultPublication;
import com.example.sms.campus.CampusInbox;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * P5 成绩区：E5-5 ~ E5-7。
 *
 * <p>三条不可含糊的口径：
 * <ul>
 *   <li>score 为 null = 未录入，与 0 分不同（BR08）；</li>
 *   <li>确认后整班永久只读，不是「提示一下仍可覆盖」（BR10）；</li>
 *   <li>并发冲突必须并列给出双方的值，不自动重试、不自动覆盖（BR12）。</li>
 * </ul>
 *
 * <p>确认校验的范围是<b>全部成员</b>，不只当前页（P5 规则 5）。
 */
@Service
public class ScoresheetService {

    private static final BigDecimal MIN_SCORE = BigDecimal.ZERO;
    private static final BigDecimal MAX_SCORE = new BigDecimal("100");
    private static final int DEFAULT_PAGE_SIZE = 4;
    private static final int MAX_PAGE_SIZE = 100;   // 防止 pageSize=1000000 这类请求
    private static final int SCAN_PAGE_SIZE = 4;
    private static final String DEFER_HOLD =
            "本班有已批准缓考。请保留草稿，联系教务在扩展模式办理缓考核分。其余成绩仍可暂存。";

    private final CourseService courseService;
    private final CourseGroupMapper groupMapper;
    private final ScoresheetMapper scoresheetMapper;
    private final ScoreMapper scoreMapper;
    private final CourseMapper courseMapper;
    private final GradeAuditRecorder audit;
    private final ResultPublication publication;
    private final CampusInbox inbox;
    private final TeachingPolicy teachingPolicy;

    public ScoresheetService(CourseService courseService, CourseGroupMapper groupMapper,
                             ScoresheetMapper scoresheetMapper, ScoreMapper scoreMapper,
                             CourseMapper courseMapper, GradeAuditRecorder audit,
                             ResultPublication publication, CampusInbox inbox, TeachingPolicy teachingPolicy) {
        this.teachingPolicy = teachingPolicy;
        this.publication = publication;
        this.inbox = inbox;
        this.courseService = courseService;
        this.groupMapper = groupMapper;
        this.scoresheetMapper = scoresheetMapper;
        this.scoreMapper = scoreMapper;
        this.courseMapper = courseMapper;
        this.audit = audit;
    }

    /** E5-5：某分组的成绩单（含全部成员的分数）。 */
    @Transactional(readOnly = true)
    public Map<String, Object> getSheet(String teacherId, String courseId, String groupId,
                                        String q, String filter, Integer page, Integer pageSize) {
        Scoresheet sheet = requireSheet(teacherId, courseId, groupId, false);
        CourseGroup group = groupMapper.findById(groupId);

        String query = q == null || q.isBlank() ? null : q.trim();
        int size = pageSize == null || pageSize < 1
                ? DEFAULT_PAGE_SIZE : Math.min(pageSize, MAX_PAGE_SIZE);
        if (!List.of("all", "missing", "failed", "from60", "from70", "from85", "ABSENT", "DEFERRED").contains(filter)) {
            throw ValidationEx.field("filter", filter, "请选择有效的成绩范围");
        }
        boolean core = teachingPolicy.coreTeaching();
        ScoreMapper.Progress progress = scoreMapper.progress(groupId, query, filter, core);
        boolean narrowed = query != null || !"all".equals(filter);
        var whole = narrowed ? scoreMapper.progress(groupId, null, "all", core) : progress;
        int total = progress.total();
        // 页码夹到 [1, 总页数]，避免出现「第 99 / 2 页」这种自相矛盾的分页条
        int maxPage = Math.max(1, (total + size - 1) / size);
        int currentPage = page == null || page < 1 ? 1 : Math.min(page, maxPage);
        int offset = (currentPage - 1) * size;

        List<ScoreCell> scores = scoreMapper.findByGroup(groupId, query, filter, size, offset, core).stream()
                .map(row -> new ScoreCell(row.getStudentId(), row.getSno(), row.getName(), row.getScore(),
                        row.getFeedback(), row.getFeedbackVersion(), row.getExamState()))
                .toList();

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("scoresheetId", sheet.getScoresheetId());
        body.put("courseId", sheet.getCourseId());
        body.put("groupId", sheet.getGroupId());
        body.put("className", group == null ? null : group.getClassNameSnapshot());
        body.put("status", sheet.getStatus());
        body.put("locked", "CONFIRMED".equals(sheet.getStatus()));
        body.put("componentMode", publication.usesComponents(sheet.getScoresheetId()));
        body.put("version", sheet.getVersion());
        if (sheet.getConfirmedAt() != null) {
            body.put("confirmedAt", Times.of(sheet.getConfirmedAt()));
            body.put("confirmedBy", sheet.getConfirmedBy());
        }
        if (query != null) {
            body.put("query", query);
        }
        body.put("total", total);
        if (narrowed) body.put("matchedOf", whole.total());
        GradeRoster roster = scoresheetMapper.inspectRoster(sheet);
        body.put("classTotal", roster.members());
        if (roster.incomplete()) body.put("rosterIssue", GradeRoster.MESSAGE);
        body.put("classRecorded", whole.recorded());
        // Query the whole class so filters and page boundaries cannot hide an approved deferral.
        if (core && "DRAFT".equals(sheet.getStatus()) && whole.recorded() < roster.members()
                && !publication.deferred(sheet.getScoresheetId(), false).isEmpty()) {
            body.put("publicationHold", DEFER_HOLD);
        }
        body.put("recorded", progress.recorded());
        if (whole.firstMissing() > 0) {
            body.put("firstMissingPage", (whole.firstMissing() - 1) / size + 1);
        }
        body.put("page", currentPage);
        body.put("pageSize", size);
        body.put("scores", scores);
        return body;
    }

    /** E5-6：基础教学模式按整班提交，扩展模式允许按行暂存。两者均校验版本。 */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> saveDraft(String teacherId, String courseId, String groupId,
                                         SaveScoresRequest request) {
        return save(teacherId, courseId, groupId, request, null);
    }

    /** Called only inside the transaction that replaces both the scheme and its components. */
    @Transactional(propagation = Propagation.MANDATORY)
    public Map<String, Object> saveComponentTotals(String teacherId, String courseId, String groupId,
                                                   SaveScoresRequest request, Runnable saveComponents) {
        return save(teacherId, courseId, groupId, request, java.util.Objects.requireNonNull(saveComponents));
    }

    private Map<String, Object> save(String teacherId, String courseId, String groupId,
                                      SaveScoresRequest request, Runnable saveComponents) {
        Scoresheet sheet = requireSheet(teacherId, courseId, groupId, true);
        rejectLocked(sheet);

        List<ScoreInput> inputs = request.scores();
        if (inputs == null || inputs.isEmpty()) {
            throw ApiException.withDetails(HttpStatus.BAD_REQUEST, "INVALID_SCORE",
                    "请至少提交一条成绩记录", Map.of("partialSave", false));
        }
        if (inputs.stream().anyMatch(java.util.Objects::isNull)) {
            throw ApiException.withDetails(HttpStatus.BAD_REQUEST, "INVALID_SCORE",
                    "成绩列表中有空记录，请核对后重试", Map.of("partialSave", false));
        }

        List<ScoreRow> latest = scoreMapper.findAllByGroup(groupId);
        Map<String, ScoreRow> latestById = new LinkedHashMap<>();
        for (ScoreRow row : latest) {
            latestById.put(row.getStudentId(), row);
        }

        Integer yourVersion = request.version();
        if (yourVersion == null || !yourVersion.equals(sheet.getVersion())) {
            // Never offer a malformed value as an intentional clear in the conflict dialog.
            if (inputs.stream().anyMatch(ScoreInput::invalidFormat)) validateScoreRows(inputs, latestById);
            throw staleVersion(sheet, yourVersion, inputs, latestById);
        }
        if (saveComponents == null && publication.usesComponents(sheet.getScoresheetId())) {
            throw ApiException.of(HttpStatus.CONFLICT, "COMPONENTS_REQUIRED",
                    "本班按分项计分，请在分项计分中更新成绩或考试状态");
        }
        if (saveComponents != null) {
            GradeRoster roster = scoresheetMapper.inspectRoster(sheet);
            roster.requireComplete();
            if (inputs.size() != roster.members()) throw GradeRoster.conflict();
        }

        var deferred = publication.deferred(sheet.getScoresheetId(),false);
        if (inputs.stream().anyMatch(input -> !input.invalidFormat() && input.score() != null
                && input.studentId() != null && deferred.contains(input.studentId())))
            throw ApiException.of(HttpStatus.CONFLICT, "DEFER_APPROVED", teachingPolicy.coreTeaching()
                    ? DEFER_HOLD : "已批准缓考，请保留缓考状态，公布后通过缓考核分办理");
        var seen = validateScoreRows(inputs, latestById);

        boolean wholeClass = saveComponents == null && teachingPolicy.coreTeaching();
        if (wholeClass) {
            GradeRoster roster = scoresheetMapper.inspectRoster(sheet);
            roster.requireComplete();
            if (seen.size() != roster.members() || !seen.equals(latestById.keySet())) {
                throw ApiException.withDetails(HttpStatus.BAD_REQUEST, "INCOMPLETE_SHEET",
                        "基础教学模式需提交全班名单，请重新核对后暂存", Map.of("partialSave", false));
            }
        }

        // An automatically filled page is not an instruction to change its marks.
        if (request.editedStudentIds() != null) {
            var selected = new HashSet<>(request.editedStudentIds());
            if (selected.isEmpty() || selected.size() != request.editedStudentIds().size()
                    || !seen.containsAll(selected)) {
                throw ApiException.of(HttpStatus.BAD_REQUEST, "INVALID_EDIT_SELECTION",
                        "修改名单为空、重复或与本次成绩不符，请核对后再暂存");
            }
            for (ScoreInput input : inputs) {
                if (!selected.contains(input.studentId()) &&
                        input.differsFrom(latestById.get(input.studentId()).getScore())) {
                    throw ApiException.of(HttpStatus.CONFLICT, "UNEXPECTED_SCORE_CHANGE",
                            "未编辑的学生成绩与当前记录不一致。全班均未保存，请重新核对后暂存");
                }
            }
        }

        // 乐观锁闸门：先原子地"占住"这一版，再写分数。
        // 抢不到（影响行数 0）说明别人在这期间改过 → 放弃本次写入。
        int bumped = scoresheetMapper.increaseVersionIfMatch(sheet.getScoresheetId(), yourVersion);
        if (bumped == 0) {
            Scoresheet fresh = scoresheetMapper.findById(sheet.getScoresheetId());
            throw staleVersion(fresh == null ? sheet : fresh, yourVersion, inputs, latestById);
        }

        LocalDateTime now = Times.now();
        for (ScoreInput input : inputs) {
            // Keep the full roster and revision checks above. Unchanged rows included
            // for whole-class validation must keep their original modification times.
            if (wholeClass && !input.differsFrom(latestById.get(input.studentId()).getScore())) continue;
            int updated = scoreMapper.updateScore(sheet.getScoresheetId(), input.studentId(),
                    input.score(), now);
            if (updated == 0) {
                scoreMapper.insertScore(sheet.getScoresheetId(), input.studentId(),
                        input.score(), now);
            }
        }

        audit.scoreChanges(teacherId, sheet, latestById, inputs, now);
        // The roster and revision must pass validation before writing components.
        // Save exam states before computing the missing count for the response.
        if (saveComponents != null) saveComponents.run();

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("version", sheet.getVersion() + 1);
        body.put("savedDraftCount", inputs.size());
        body.put("untouchedPagesPreserved", true);
        body.put("courseStats", courseStats(courseId));
        return body;
    }

    /** E5-7：最终确认（整班永久只读；校验范围含全部成员）。 */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Object> confirm(String teacherId, String courseId, String groupId, Integer reviewedVersion) {
        Scoresheet sheet = requireSheet(teacherId, courseId, groupId, true);
        rejectLocked(sheet);

        // Check the revision shown in the review dialog while holding the same lock as writers.
        if (reviewedVersion == null) {
            throw ValidationEx.field("version", null, "公布前请重新核对成绩单版本");
        }
        if (!reviewedVersion.equals(sheet.getVersion())) {
            throw ApiException.withDetails(HttpStatus.CONFLICT, "STALE_VERSION",
                    "核对期间成绩或名单已更新，请重新检查后再公布",
                    Map.of("yourVersion", reviewedVersion, "currentVersion", sheet.getVersion()));
        }
        GradeRoster roster = scoresheetMapper.inspectRoster(sheet);
        roster.requireComplete();
        List<ScoreRow> all = scoreMapper.findAllByGroup(groupId);
        if (all.size() != roster.members()) throw GradeRoster.conflict();
        var exempt = publication.validate(sheet, all);
        List<Map<String, Object>> notRecorded = new ArrayList<>();
        List<Map<String, Object>> invalid = new ArrayList<>();
        for (int index = 0; index < all.size(); index++) {
            ScoreRow row = all.get(index);
            if (row.getScore() == null) {
                // A classroom confirmation is irreversible, including after an extended draft is reopened.
                if (!teachingPolicy.coreTeaching() && exempt.contains(row.getStudentId())) continue;
                Map<String, Object> item = new LinkedHashMap<>();
                // Both full validation and paged reads use ORDER BY st.sno.
                item.put("position", index + 1);
                item.put("studentId", row.getStudentId());
                item.put("sno", row.getSno());
                item.put("name", row.getName());
                if (row.getExamState() != null) item.put("examState", row.getExamState());
                notRecorded.add(item);
            } else if (scoreError(row.getScore()) != null) {
                var item = FieldErrors.scoreRow(row.getStudentId(), row.getSno(), row.getName(),
                        row.getScore(), scoreError(row.getScore()));
                item.put("position", index + 1);
                invalid.add(item);
            }
        }

        if (!notRecorded.isEmpty() || !invalid.isEmpty()) {
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("notRecorded", notRecorded);
            details.put("invalid", invalid);
            details.put("scannedPages", scannedPages(all.size()));
            throw ApiException.withDetails(HttpStatus.CONFLICT, "INCOMPLETE_SHEET",
                    teachingPolicy.coreTeaching() && !exempt.isEmpty()
                            ? "本班仍有空分。基础教学模式公布后永久只读，请先核实缺考或缓考记录，保留草稿。"
                            : "本班仍有未录入或非法的分数，整班不公布", details);
        }

        LocalDateTime now = Times.now();
        // 条件更新：只有"当前仍是草稿 + 版本没变"才置为已确认。
        // 两个人同时点确认时，只有第一个能成功，confirmed_by 不会被后者覆盖。
        int rows = scoresheetMapper.confirmIfDraft(sheet.getScoresheetId(), sheet.getVersion(),
                now, teacherId);
        if (rows == 0) {
            Scoresheet fresh = scoresheetMapper.findById(sheet.getScoresheetId());
            if (fresh != null && "CONFIRMED".equals(fresh.getStatus())) {
                rejectLocked(fresh);          // → 409 SHEET_LOCKED
            }
            throw ApiException.of(HttpStatus.CONFLICT, "STALE_VERSION",
                    "成绩单在确认过程中被修改，请刷新后重新确认");
        }

        audit.published(teacherId, sheet, now);
        String title = courseService.requireOwnedCourse(teacherId, courseId).getName();
        for (ScoreRow row : all.stream().sorted(java.util.Comparator.comparing(ScoreRow::getStudentId)).toList()) {
            inbox.notify("STUDENT", row.getStudentId(), "《" + title + "》已完成成绩确认，请查看本人结果。",
                    "transcript", "published-" + sheet.getScoresheetId());
        }

        inbox.gradesPublished(teacherId);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", "CONFIRMED");
        body.put("locked", true);
        body.put("confirmedAt", Times.of(now));
        body.put("studentVisible", true);
        body.put("otherGroupsAffected", false);
        return body;
    }

    private static Set<String> validateScoreRows(List<ScoreInput> inputs, Map<String, ScoreRow> latestById) {
        // 先整体校验：只要有一行非法，整次暂存都不生效（不做部分保存）
        List<Map<String, Object>> fieldErrors = new ArrayList<>();
        var seen = new HashSet<String>();
        for (int index = 0; index < inputs.size(); index++) {
            ScoreInput input = inputs.get(index);
            ScoreRow known = latestById.get(input.studentId());
            String reason = known == null ? "该学生不在本成绩单中"
                    : !seen.add(input.studentId()) ? "同一学生的成绩重复提交"
                    : input.invalidFormat() ? "分数格式不正确，请输入数字或使用清空操作"
                    : scoreError(input.score());
            if (reason != null) {
                var error = FieldErrors.scoreRow(input.studentId(), known == null ? null : known.getSno(),
                        known == null ? null : known.getName(), input.score(), reason);
                error.put("row", index + 1);
                fieldErrors.add(error);
            }
        }
        if (!fieldErrors.isEmpty()) {
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("fieldErrors", fieldErrors);
            details.put("partialSave", false);
            throw ApiException.withDetails(HttpStatus.BAD_REQUEST, "INVALID_SCORE",
                    "存在非法分数，本次没有保存任何一行", details);
        }
        return seen;
    }

    private ApiException staleVersion(Scoresheet sheet, Integer yourVersion,
                                      List<ScoreInput> inputs,
                                      Map<String, ScoreRow> latestById) {
        List<Map<String, Object>> yourValues = new ArrayList<>();
        if (inputs != null) {
            for (ScoreInput input : inputs) {
                ScoreRow known = latestById.get(input.studentId());
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("studentId", input.studentId());
                row.put("name", known == null ? null : known.getName());
                row.put("score", input.score());
                yourValues.add(row);
            }
        }

        List<Map<String, Object>> latestValues = new ArrayList<>();
        for (ScoreRow row : latestById.values()) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("studentId", row.getStudentId());
            // A later roster read may no longer include this student. Only use this sheet's rows.
            item.put("sno", row.getSno());
            item.put("name", row.getName());
            item.put("score", row.getScore());
            if (row.getExamState() != null) {
                item.put("examState", row.getExamState());
            }
            latestValues.add(item);
        }

        Map<String, Object> details = new LinkedHashMap<>();
        details.put("yourVersion", yourVersion);
        details.put("currentVersion", sheet.getVersion());
        details.put("yourValues", yourValues);
        details.put("latestValues", latestValues);
        details.put("rejectedWrite", true);
        return ApiException.withDetails(HttpStatus.CONFLICT, "STALE_VERSION",
                "该成绩单已被其他窗口更新", details);
    }

    private Map<String, Object> courseStats(String courseId) {
        CourseListRow stat = courseMapper.findStatById(courseId, teachingPolicy.coreTeaching());
        Map<String, Object> stats = new LinkedHashMap<>();
        stats.put("totalStudents", stat == null || stat.getTotalStudents() == null
                ? 0 : stat.getTotalStudents());
        stats.put("notRecorded", stat == null || stat.getNotRecorded() == null
                ? 0 : stat.getNotRecorded());
        stats.put("failed", stat == null || stat.getFailed() == null ? 0 : stat.getFailed());
        return stats;
    }

    private void rejectLocked(Scoresheet sheet) {
        if (!"CONFIRMED".equals(sheet.getStatus())) {
            return;
        }
        Map<String, Object> details = new LinkedHashMap<>();
        details.put("locked", true);
        details.put("lockedAt", Times.of(sheet.getConfirmedAt()));
        details.put("lockedBy", sheet.getConfirmedBy());
        details.put("noWrite", true);
        throw ApiException.withDetails(HttpStatus.CONFLICT, "SHEET_LOCKED",
                "该班级成绩单已最终确认，不能再修改", details);
    }

    private Scoresheet requireSheet(String teacherId, String courseId, String groupId, boolean forWrite) {
        if (forWrite) courseMapper.lockById(courseId);
        courseService.requireOwnedCourse(teacherId, courseId);

        CourseGroup group = groupMapper.findById(groupId);
        if (group == null || !group.getCourseId().equals(courseId)) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该班级分组不存在");
        }
        // Writers wait on this sheet only. READ_COMMITTED lets the subsequent score query
        // see the winning writer's values too, not an earlier permission-check snapshot.
        Scoresheet sheet = forWrite ? scoresheetMapper.findByGroupIdForUpdate(groupId)
                                    : scoresheetMapper.findByGroupId(groupId);
        if (sheet == null || !courseId.equals(sheet.getCourseId())) {
            throw ApiException.of(HttpStatus.NOT_FOUND, "NOT_FOUND", "该成绩单不存在");
        }
        return sheet;
    }

    /** 分数校验：0—100 且最多一位小数；null 合法（表示未录入）。 */
    static String scoreError(BigDecimal score) {
        if (score == null) {
            return null;
        }
        String range = score.compareTo(MIN_SCORE) < 0 ? "分数低于 0" :
                score.compareTo(MAX_SCORE) > 0 ? "分数超过 100" : null;
        if (score.stripTrailingZeros().scale() <= 1) return range;
        return (range == null ? "" : range + "，") + "分数最多保留一位小数";
    }

    private static List<Integer> scannedPages(int total) {
        int pages = total == 0 ? 1 : (total + SCAN_PAGE_SIZE - 1) / SCAN_PAGE_SIZE;
        List<Integer> result = new ArrayList<>();
        for (int i = 1; i <= pages; i++) {
            result.add(i);
        }
        return result;
    }
}
