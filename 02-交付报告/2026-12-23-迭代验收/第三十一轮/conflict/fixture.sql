-- Loaded after the teaching fixture, only inside a temporary H2 database.
-- Keep the sheet, replace every identity in this group with a synthetic record.
DELETE FROM score WHERE scoresheet_id='sh_01a';
DELETE FROM course_member WHERE group_id='grp_01a';
UPDATE campus_offering SET capacity=120 WHERE course_id='crs_01';
UPDATE campus_room SET capacity=120 WHERE room_id='rm_a';
UPDATE campus_term SET ends_on='2099-01-31' WHERE term_id='term_autumn';

INSERT INTO student(student_id,sno,name,class_id,created_at)
SELECT CONCAT('r31_',LPAD(CAST(x AS VARCHAR),3,'0')),
       CONCAT('209931',LPAD(CAST(CASE WHEN x=102 THEN 5 WHEN x=103 THEN 995 ELSE 10*x END AS VARCHAR),4,'0')),
       CASE WHEN x IN (1,50,51,52,102,103) THEN '同名样本' ELSE CONCAT('样本',x) END,
       'cls_01',CURRENT_TIMESTAMP
FROM SYSTEM_RANGE(1,103);
INSERT INTO course_member(course_id,student_id,group_id,joined_class_id,joined_class_name,joined_at)
SELECT 'crs_01',student_id,'grp_01a','cls_01','2026计算机应用1班',CURRENT_TIMESTAMP
FROM student WHERE student_id BETWEEN 'r31_001' AND 'r31_101';
INSERT INTO score(scoresheet_id,student_id,score,updated_at)
SELECT 'sh_01a',student_id,
       CASE student_id WHEN 'r31_002' THEN 0 WHEN 'r31_003' THEN NULL
            WHEN 'r31_101' THEN 99.5 ELSE 10+CAST(RIGHT(student_id,3) AS INT)*0.1 END,
       CURRENT_TIMESTAMP
FROM course_member WHERE group_id='grp_01a';
