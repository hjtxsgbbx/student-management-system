-- Runs only in an isolated H2 test JVM after the teaching fixture.
DELETE FROM score WHERE scoresheet_id='sh_01a';
DELETE FROM course_member WHERE group_id='grp_01a';
UPDATE campus_offering SET capacity=30 WHERE course_id='crs_01';
UPDATE campus_room SET capacity=30 WHERE room_id='rm_a';
UPDATE campus_term SET ends_on='2099-01-31' WHERE term_id='term_autumn';

INSERT INTO student(student_id,sno,name,class_id,created_at)
SELECT CONCAT('r31_',LPAD(CAST(x AS VARCHAR),3,'0')),
       CONCAT('209931',LPAD(CAST(x AS VARCHAR),4,'0')),
       CASE x WHEN 9 THEN '暂离样本' WHEN 10 THEN '加入甲' WHEN 11 THEN '加入乙'
              WHEN 12 THEN '加入丙' ELSE '同名样本' END,
       'cls_01',CURRENT_TIMESTAMP
FROM SYSTEM_RANGE(1,12);
INSERT INTO course_member(course_id,student_id,group_id,joined_class_id,joined_class_name,joined_at)
SELECT 'crs_01',student_id,'grp_01a','cls_01','2026计算机应用1班',CURRENT_TIMESTAMP
FROM student WHERE student_id BETWEEN 'r31_001' AND 'r31_009';
INSERT INTO score(scoresheet_id,student_id,score,updated_at)
SELECT 'sh_01a',student_id,10+CAST(RIGHT(student_id,3) AS INT),CURRENT_TIMESTAMP
FROM course_member WHERE group_id='grp_01a' AND student_id<>'r31_009';
