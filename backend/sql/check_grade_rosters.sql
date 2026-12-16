-- MySQL 8，V3 及以后。只读核查，不输出学生身份。转班后仍按入课时的班级快照核对。
WITH saved AS (
    SELECT scoresheet_id, student_id FROM score
    UNION
    SELECT scoresheet_id, student_id FROM result_component
), detached AS (
    SELECT d.scoresheet_id, COUNT(*) AS detached_grades
    FROM saved d
    JOIN scoresheet sh ON sh.scoresheet_id = d.scoresheet_id
    LEFT JOIN course_member m ON m.course_id = sh.course_id
        AND m.group_id = sh.group_id AND m.student_id = d.student_id
    WHERE m.student_id IS NULL
    GROUP BY d.scoresheet_id
)
SELECT sh.scoresheet_id, sh.course_id, sh.group_id, sh.status,
       COUNT(m.student_id) AS members, COUNT(st.student_id) AS matched_profiles,
       COALESCE(d.detached_grades, 0) AS detached_grades
FROM scoresheet sh
LEFT JOIN course_group g ON g.group_id = sh.group_id AND g.course_id = sh.course_id
LEFT JOIN course_member m ON m.group_id = sh.group_id
    OR (m.course_id = sh.course_id AND m.joined_class_id = g.class_id)
LEFT JOIN student st ON st.student_id = m.student_id AND m.course_id = g.course_id
    AND m.group_id = g.group_id AND m.joined_class_id = g.class_id
LEFT JOIN detached d ON d.scoresheet_id = sh.scoresheet_id
GROUP BY sh.scoresheet_id, sh.course_id, sh.group_id, sh.status, d.detached_grades
HAVING COUNT(m.student_id) = 0 OR COUNT(m.student_id) <> COUNT(st.student_id)
    OR COALESCE(d.detached_grades, 0) > 0
UNION ALL
-- 入课快照没有对应的分组或成绩单时，从成员侧反查。
SELECT NULL, m.course_id, m.group_id, 'NO_SHEET', COUNT(*), 0, 0
FROM course_member m
WHERE NOT EXISTS (
    SELECT 1 FROM course_group g JOIN scoresheet sh
        ON sh.course_id = g.course_id AND sh.group_id = g.group_id
    WHERE g.course_id = m.course_id AND g.class_id = m.joined_class_id
)
GROUP BY m.course_id, m.group_id
ORDER BY course_id, group_id;
