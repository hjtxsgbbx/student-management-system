-- 旧库导入前后均可执行。只列出缺档、空名单或课程归属异常的成绩单，不输出个人信息。
SELECT sh.scoresheet_id, sh.course_id, sh.group_id, sh.status,
       COUNT(m.student_id) AS members, COUNT(st.student_id) AS matched_profiles
FROM scoresheet sh
LEFT JOIN course_group g ON g.group_id = sh.group_id AND g.course_id = sh.course_id
LEFT JOIN course_member m ON m.group_id = sh.group_id
LEFT JOIN student st ON st.student_id = m.student_id AND m.course_id = g.course_id
GROUP BY sh.scoresheet_id, sh.course_id, sh.group_id, sh.status
HAVING COUNT(m.student_id) = 0 OR COUNT(m.student_id) <> COUNT(st.student_id)
ORDER BY sh.course_id, sh.group_id;
