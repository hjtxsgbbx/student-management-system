package com.example.sms.auth.dto;

import java.util.List;

/**
 * GET /api/me 的响应：身份 + 当前身份的导航项。
 *
 * @param department 教师为所属部门；学生为当前班级名（顶栏用户条用）
 */
public record MeResponse(String userId, String loginName, String name, String role,
                         String department, List<NavigationItem> navigation, boolean coreTeaching) {
}
