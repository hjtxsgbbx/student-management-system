-- ============================================================
-- 把 id_seq 序号表与现有数据对齐（MySQL / H2 均可）
-- ============================================================
-- 什么时候需要跑：
--   1. 你用 02-data.sql 全新导入 → **不需要**，种子已经把序号设好了；
--   2. 你把历史数据（或从别处导出的 data）灌进来 → **需要跑一次**，
--      否则发号器会从旧值开始，撞上已有 ID。撞上不会崩（有重试），但会白白浪费几次重试。
--   3. 手工改过 course / school_class / course_group / scoresheet 的 ID → 也要重跑。
--
-- 判定方法：跑完看 next_val 是否 >= 各表的最大编号。
-- ============================================================

-- 课程：crs_13 → 13
UPDATE id_seq
SET next_val = COALESCE((SELECT MAX(CAST(SUBSTRING(course_id, 5) AS UNSIGNED)) FROM course), 0)
WHERE seq_name = 'course';

-- 班级：cls_07 → 7
UPDATE id_seq
SET next_val = COALESCE((SELECT MAX(CAST(SUBSTRING(class_id, 5) AS UNSIGNED)) FROM school_class), 0)
WHERE seq_name = 'class';

-- 分组：grp_06b → 6（取前两位数字）
UPDATE id_seq
SET next_val = COALESCE((SELECT MAX(CAST(SUBSTRING(group_id, 5, 2) AS UNSIGNED)) FROM course_group), 0)
WHERE seq_name = 'group';

-- 成绩单：sh_06a → 6
UPDATE id_seq
SET next_val = COALESCE((SELECT MAX(CAST(SUBSTRING(scoresheet_id, 4, 2) AS UNSIGNED)) FROM scoresheet), 0)
WHERE seq_name = 'scoresheet';

-- 核对
SELECT seq_name, next_val FROM id_seq ORDER BY seq_name;
