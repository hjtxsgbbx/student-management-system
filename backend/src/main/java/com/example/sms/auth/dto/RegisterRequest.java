package com.example.sms.auth.dto;

/**
 * 学生自助注册（E1-3）。
 *
 * <p>只能给「教师已建好的学生档案」补一个账号，<b>不能凭空造人</b>：
 * 学号必须已在名单里，姓名必须与名单一致。
 * 这样既保留了「账号由教师掌控」的设计（BR04），又让学生自己设置口令，
 * 不必由教师逐个告知初始口令。
 */
public record RegisterRequest(String sno, String name, String password) {
}
