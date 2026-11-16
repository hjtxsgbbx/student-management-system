package com.example.sms.course.dto;

/**
 * 课程的三项统计（BR13 / S22）。
 *
 * @param totalStudents 课程实际成员数
 * @param notRecorded   未录入人数（score 为 null）
 * @param failed        不及格人数（已填且 &lt; 60，含草稿）
 */
public record CourseStats(int totalStudents, int notRecorded, int failed) {
}
