-- MySQL 8.4 只读检查。每行代表一个存在档案缺口的课程分组，不输出姓名和学号。
-- 同时检查草稿与已公布成绩单。结果为空仅说明本次快照未发现缺少学生档案的成员。
SELECT m.course_id, m.group_id, sh.scoresheet_id, sh.status,
       COUNT(*) AS roster_count,
       COUNT(st.student_id) AS profile_count,
       COUNT(*) - COUNT(st.student_id) AS missing_profiles
FROM course_member AS m
LEFT JOIN student AS st ON st.student_id = m.student_id
LEFT JOIN scoresheet AS sh ON sh.group_id = m.group_id AND sh.course_id = m.course_id
GROUP BY m.course_id, m.group_id, sh.scoresheet_id, sh.status
HAVING COUNT(*) > COUNT(st.student_id)
ORDER BY m.course_id, m.group_id;
