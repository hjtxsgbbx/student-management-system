package com.example.sms.workspace.dto;

import java.util.List;

/** 按班批量加入（预览与执行同一接口，dryRun 区分）。 */
public record BulkMemberRequest(Boolean dryRun, String classId, List<String> studentIds,
                                String expectedCourseVersion, MemberPreview preview) {
}
