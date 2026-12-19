package com.example.sms.workspace;

import com.example.sms.auth.AuthContext;
import com.example.sms.auth.CurrentUser;
import com.example.sms.workspace.dto.BulkMemberRequest;
import com.example.sms.workspace.dto.SaveScoresRequest;
import com.example.sms.workspace.dto.SingleMemberRequest;
import java.util.Map;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * P5 课程工作台：E5-1 ~ E5-7。
 *
 * <p>批量加入按设计稿写作 {@code /members:bulk}；为兼容部分容器对冒号的处理，
 * 同时接受 {@code /members/bulk}。
 */
@RestController
@RequestMapping("/api/teacher/courses/{courseId}")
public class WorkspaceController {

    private final MemberService memberService;
    private final ScoresheetService scoresheetService;

    public WorkspaceController(MemberService memberService, ScoresheetService scoresheetService) {
        this.memberService = memberService;
        this.scoresheetService = scoresheetService;
    }

    /** E5-1：课程成员，按加入时班级分组。 */
    @GetMapping("/members")
    public Map<String, Object> members(@PathVariable String courseId) {
        CurrentUser user = AuthContext.requireTeacher();
        return memberService.getMembers(user.userId(), courseId);
    }

    /** E5-2：按班批量加入（dryRun=true 只预览）。 */
    @PostMapping({"/members:bulk", "/members/bulk"})
    public Map<String, Object> addBulk(@PathVariable String courseId,
                                       @RequestBody BulkMemberRequest request) {
        CurrentUser user = AuthContext.requireTeacher();
        return memberService.addBulk(user.userId(), courseId, request);
    }

    /** E5-3：单人加入。 */
    @PostMapping("/members")
    public Map<String, Object> addOne(@PathVariable String courseId,
                                      @RequestBody SingleMemberRequest request) {
        CurrentUser user = AuthContext.requireTeacher();
        return memberService.addOne(user.userId(), courseId, request.studentId(), request.expectedCourseVersion());
    }

    /** E5-4：移除成员。 */
    @DeleteMapping("/members/{studentId}")
    public Map<String, Object> removeMember(@PathVariable String courseId,
                                            @PathVariable String studentId,
                                            @RequestParam(required = false) String expectedRosterVersion) {
        CurrentUser user = AuthContext.requireTeacher();
        return memberService.removeMember(user.userId(), courseId, studentId, expectedRosterVersion);
    }

    /** E5-5：某班级分组的成绩单。 */
    @GetMapping("/scoresheets/{groupId}")
    public Map<String, Object> scoresheet(@PathVariable String courseId,
                                          @PathVariable String groupId,
                                          @RequestParam(required = false) String q,
                                          @RequestParam(defaultValue = "all") String filter,
                                          @RequestParam(required = false) Integer page,
                                          @RequestParam(required = false) Integer pageSize) {
        CurrentUser user = AuthContext.requireTeacher();
        return scoresheetService.getSheet(user.userId(), courseId, groupId, q, filter, page, pageSize);
    }

    /** E5-6：暂存（仅更新提交的行，带版本号）。 */
    @PutMapping("/scoresheets/{groupId}")
    public Map<String, Object> saveDraft(@PathVariable String courseId,
                                         @PathVariable String groupId,
                                         @RequestBody SaveScoresRequest request) {
        CurrentUser user = AuthContext.requireTeacher();
        return scoresheetService.saveDraft(user.userId(), courseId, groupId, request);
    }

    /** E5-7：最终确认（整班永久只读）。 */
    @PostMapping("/scoresheets/{groupId}/confirm")
    public Map<String, Object> confirm(@PathVariable String courseId,
                                       @PathVariable String groupId,
                                       @RequestParam(required = false) Integer version) {
        CurrentUser user = AuthContext.requireTeacher();
        return scoresheetService.confirm(user.userId(), courseId, groupId, version);
    }
}
