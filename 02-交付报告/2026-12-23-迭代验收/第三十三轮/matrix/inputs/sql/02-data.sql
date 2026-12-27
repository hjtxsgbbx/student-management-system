-- ============================================================
-- 学生管理系统 · 种子数据
-- 直接对应 系统页面设计详情/mock/_seed.json（同源改名不改 ID）
-- 固定教学初始凭据：123456（设计稿 globals.teachingCredential）
-- ============================================================
-- 口径提示（BR08／BR13，写在这份数据里最直观）：
--   crs_01 共 8 名成员，分数为 未录入 / 0 / 59.9 / 60 与 未录入 / 75.5 / 88 / 45
--   → totalStudents=8、notRecorded=2、failed=3（0 与 59.9 与 45 计不及格）
-- ============================================================

-- ---------- 教师 ----------
INSERT INTO teacher (teacher_id, login_name, name, password, department, created_at) VALUES
('t_01', 'teacher01', '李明', '$argon2id$v=19$m=19456,t=2,p=1$FpADy5JT/5U3TgoLsAWtOA$rPIFxk9EyPjLP+Tx8zGV+JerzXo9jVPpmhQmGatULwM', '计算机系', '2026-08-15 09:00:00'),
('t_02', 'teacher02', '王芳', '$argon2id$v=19$m=19456,t=2,p=1$Aq/h9ZpwmQybwwMMHUDt4Q$yzJ+L3j6oL+I8GkfbB/DJyKr04LhvdWMRnVQwoUQNM4', '计算机系', '2026-08-15 09:05:00');

-- ---------- 班级（共享目录） ----------
INSERT INTO school_class (class_id, name, created_at) VALUES
('cls_01', '2026计算机应用1班', '2026-08-20 09:00:00'),
('cls_02', '2026计算机应用2班', '2026-08-20 09:05:00'),
('cls_03', '2026软件技术1班',   '2026-08-20 09:10:00'),
('cls_04', '2026网络技术1班',   '2026-08-20 09:15:00');

-- ---------- 学生（33 人；student_id = stu_ + 学号第 5-6 位 + 第 9-10 位） ----------
INSERT INTO student (student_id, sno, name, class_id, login_name, password, created_at) VALUES
('stu_0101', '2026010101', '张伟', 'cls_01', 's2026010101', '$argon2id$v=19$m=19456,t=2,p=1$Zpvxall58FBI5M6BzRW5Yw$ZFwNh/EYENRVCxgkdh+9h7ukMHVArWitr0xFJrrgkeA', '2026-08-21 09:00:00'),
('stu_0102', '2026010102', '李静', 'cls_01', 's2026010102', '$argon2id$v=19$m=19456,t=2,p=1$xXWXKrTplr/8+Py5d+K56Q$E5y5XAyHeaXEidLeteBpxjZaew/xh7azykBy7xxcI/k', '2026-08-21 09:01:00'),
('stu_0103', '2026010103', '王强', 'cls_01', 's2026010103', '$argon2id$v=19$m=19456,t=2,p=1$lMGDOUrwaAUNVDS3X00JOA$d9TSuSTElgZR6kGDqt6KXOAleaq/PRh8//acu1jr6C8', '2026-08-21 09:02:00'),
('stu_0104', '2026010104', '赵敏', 'cls_01', 's2026010104', '$argon2id$v=19$m=19456,t=2,p=1$miGh1iiYll44umH+vekzHg$c87Y2oQoZJLGp2rQiw+ORJHStqo0m8kP1HiGgBQEPVQ', '2026-08-21 09:03:00'),
('stu_0105', '2026010105', '陈晨', 'cls_01', 's2026010105', '$argon2id$v=19$m=19456,t=2,p=1$v+GZS225zSnHiqQlV4p0JQ$/HMBruRLDCjXOCmRlVGjcjSth3wmA66DKJBi4UF1I7E', '2026-08-21 09:04:00'),
('stu_0106', '2026010106', '刘洋', 'cls_01', 's2026010106', '$argon2id$v=19$m=19456,t=2,p=1$FSSRwSqw2I4FnKy0+alSLg$/R2ANmOE2yBeZgkm+RZ+RodLInZUK+B5Kx46/zPt9KM', '2026-08-21 09:05:00'),
('stu_0201', '2026010201', '孙悦', 'cls_02', 's2026010201', '$argon2id$v=19$m=19456,t=2,p=1$zj22RHWPEZjvc2iHaGUURA$hRMDjz9MS8z3bsnnDLkjs1UJRkBtBGOinOil3ogYwjY', '2026-08-21 09:10:00'),
('stu_0202', '2026010202', '周航', 'cls_02', 's2026010202', '$argon2id$v=19$m=19456,t=2,p=1$jmTVme5tDtSNOpbhaeLpCA$RpBlanHQ1KI35Nbm+vuiUfWxadcPkaCiulB3FKWo428', '2026-08-21 09:11:00'),
('stu_0203', '2026010203', '吴迪', 'cls_02', 's2026010203', '$argon2id$v=19$m=19456,t=2,p=1$ACllfNepX+aEW/1PPhlPkw$4Fjv8o4i7v3n/82RTQbHTup1F58HPVa4HUy3BDxLqIw', '2026-08-21 09:12:00'),
('stu_0204', '2026010204', '郑爽', 'cls_02', 's2026010204', '$argon2id$v=19$m=19456,t=2,p=1$rJmouqYi0Zq/3U//DiGPzw$I1o4a4soJeyMjD5xxTApwrCrXZY8srOzTV22qDkQrSU', '2026-08-21 09:13:00'),
('stu_0205', '2026010205', '何磊', 'cls_02', 's2026010205', '$argon2id$v=19$m=19456,t=2,p=1$sEG99lZSiF5u3W5vLQQXxA$5eu00IhGK8PelNvzBksK+AfO7wMzu0oLplu2oLcomjw', '2026-08-21 09:14:00'),
('stu_0206', '2026010206', '马晓', 'cls_02', 's2026010206', '$argon2id$v=19$m=19456,t=2,p=1$v9DTl+Vx7zemzpK7AGWR1g$djRayBI8u9q1BxbejtQDrT3vNTxXBONlr0sf33m7pak', '2026-08-21 09:15:00'),
('stu_0207', '2026010207', '徐蕾', 'cls_02', 's2026010207', '$argon2id$v=19$m=19456,t=2,p=1$LBc8Baxplit9omp9JSUCOA$7JGkUedm/Yamik2ShgQxajefPUUHOLw79a0VQ9RbN3M', '2026-08-21 09:16:00'),
('stu_0208', '2026010208', '高翔', 'cls_02', 's2026010208', '$argon2id$v=19$m=19456,t=2,p=1$4M54zUtcdlDYhZVtfHRQVw$hU4oRMDqCSWjSUGnFgREgjxBpjUvqSlzHUyLzoDPOHg', '2026-08-21 09:17:00'),
('stu_0209', '2026010209', '林颖', 'cls_02', 's2026010209', '$argon2id$v=19$m=19456,t=2,p=1$lJyomk+++KH6kqW7oOtRjQ$Dvwoo8I0wkiz23sfokX3uYTlije25coFZUJSWPZzn4M', '2026-08-21 09:18:00'),
('stu_0210', '2026010210', '谢宇', 'cls_02', 's2026010210', '$argon2id$v=19$m=19456,t=2,p=1$ov82Pzydbiy57Q2w/5A/7Q$k8ittSKLRuraRPPSIelOUAOMRd0kPEZdQLrlre1UWH4', '2026-08-21 09:19:00'),
('stu_0301', '2026010301', '沈炎', 'cls_03', 's2026010301', '$argon2id$v=19$m=19456,t=2,p=1$pZQ6ljQlFfTB5FYQTiJLVg$sWX69P6yCx34NGakOVg96+2IuJkszUXOKUCIvhNPF/c', '2026-08-21 09:20:00'),
('stu_0302', '2026010302', '罗静', 'cls_03', 's2026010302', '$argon2id$v=19$m=19456,t=2,p=1$5Oc4ZZO0Zoyzatz6VYg31A$y5O4NvX4ce2r0Jcd9QNHvWPQ8myh+s/ET5zlMJDw4eI', '2026-08-21 09:21:00'),
('stu_0303', '2026010303', '蒋涛', 'cls_03', 's2026010303', '$argon2id$v=19$m=19456,t=2,p=1$+KjwdxEZBvZVZHJYimznKg$g8QMZOL6AXWvpcBVPYUjnEvOkezaFUxHPduQSuSwwkw', '2026-08-21 09:22:00'),
('stu_0304', '2026010304', '韩雪', 'cls_03', 's2026010304', '$argon2id$v=19$m=19456,t=2,p=1$/J1FIqCXIKHK1dnOW0AnLg$P6qIx3PJhyyL1AMZxiYcOT+reAfSN8SiKlVXQ1EquLQ', '2026-08-21 09:23:00'),
('stu_0305', '2026010305', '顾凡', 'cls_03', 's2026010305', '$argon2id$v=19$m=19456,t=2,p=1$S3b01wknlEl/F8f9yoB7rA$KxNDBtBdy8IP2GyBkoNppmLGE8cr6prFtZCT31cx51w', '2026-08-21 09:24:00'),
('stu_0306', '2026010306', '卢薇', 'cls_03', 's2026010306', '$argon2id$v=19$m=19456,t=2,p=1$gjrBM526UurzYfkftLeJPg$L1ewskcpZ+B6d+gE0vXD9CIJqkhiz2TveYjvL7huW80', '2026-08-21 09:25:00'),
('stu_0307', '2026010307', '邓超', 'cls_03', 's2026010307', '$argon2id$v=19$m=19456,t=2,p=1$jZyDemJvAV4Lj4XyVxl0Gw$jNtz4VUOq3ZAA7MFGaHlObGjdoaXMGVtIlX0O4IhUUI', '2026-08-21 09:26:00'),
('stu_0308', '2026010308', '冯雷', 'cls_03', 's2026010308', '$argon2id$v=19$m=19456,t=2,p=1$2M0OOIepUYv7CpWlr/P+3w$AjoXW3YKSVqL5h15HHZWieIcEoaaNVq9bemDJqmdQ28', '2026-08-21 09:27:00'),
('stu_0309', '2026010309', '曹蕾', 'cls_03', 's2026010309', '$argon2id$v=19$m=19456,t=2,p=1$07hTH2wq6jPlEmheL//zOg$9k9DBMEQEw1a3ee8ADufEcHjarGKT8bMUy2TQ/Lf6po', '2026-08-21 09:28:00'),
('stu_0401', '2026010401', '唐宁', 'cls_04', 's2026010401', '$argon2id$v=19$m=19456,t=2,p=1$SG+1+U/8xDHgnL66qazYfQ$dgSMBjYUPXquHMv43LvwDvWtTyTdt8H/Hm52O0/VKs8', '2026-08-21 09:30:00'),
('stu_0402', '2026010402', '韦嘉', 'cls_04', 's2026010402', '$argon2id$v=19$m=19456,t=2,p=1$r2CaEYs72cEeG4UaDPMkbQ$Oti+Zk/AkGxkXHx/1EjKBwlBIej9l+Eg4vglXKQIwSs', '2026-08-21 09:31:00'),
('stu_0403', '2026010403', '邱阳', 'cls_04', 's2026010403', '$argon2id$v=19$m=19456,t=2,p=1$ZDHIUvlzl+nx29nvvxD/MA$isrJ2ws4ztGJAv86yB584FRVLM+OAFDQi4DvstniB3g', '2026-08-21 09:32:00'),
('stu_0404', '2026010404', '侯月', 'cls_04', 's2026010404', '$argon2id$v=19$m=19456,t=2,p=1$jgyjNH80dwcgzOSJ2QGawQ$wE6BtpWC5QfPjz1MLPYHLLcjHAPTTIJiJdUpUpgaOyM', '2026-08-21 09:33:00'),
('stu_0405', '2026010405', '石磊', 'cls_04', 's2026010405', '$argon2id$v=19$m=19456,t=2,p=1$5fStqU30lASGxMxMjCzGAA$9drat5hdKzxjgr9Ip2J2HhaqF347BfMqigEevNjZ8G8', '2026-08-21 09:34:00'),
('stu_0406', '2026010406', '崔颖', 'cls_04', 's2026010406', '$argon2id$v=19$m=19456,t=2,p=1$kvPX/PEzQpvPjXdRM9ZAUg$Q2EIL7o5XhAr3/Nrh7vG6GvH4TlXMfLiWJPDiLP65o4', '2026-08-21 09:35:00'),
('stu_0407', '2026010407', '岳鹏', 'cls_04', 's2026010407', '$argon2id$v=19$m=19456,t=2,p=1$qwk/TygBaN6OEqtXqgUmLA$AqM+rCee8kHUYw244w85C7p1DPhj/p3ac75JEVAYU9M', '2026-08-21 09:36:00'),
('stu_0408', '2026010408', '龚悦', 'cls_04', NULL, NULL, '2026-08-21 09:37:00');

-- ---------- 课程 ----------
-- crs_05 属于 t_02（王芳）：用于验证「越权请求他人课程必须被拒绝且不返回任何数据」
INSERT INTO course (course_id, code, name, owner_teacher_id, created_at) VALUES
('crs_01', 'JAVA2026A', 'JavaWeb 应用开发',        't_01', '2026-09-01 08:30:00'),
('crs_02', 'WEB-101',   'Web 前端基础',            't_01', '2026-09-02 09:00:00'),
('crs_03', 'DB-201',    '数据库应用',              't_01', '2026-09-03 10:00:00'),
('crs_04', 'PY-101',    'Python 程序设计',         't_01', '2026-09-05 11:00:00'),
('crs_05', 'PY-301',    'Python 程序设计（提高）', 't_02', '2026-09-06 09:30:00');

-- ---------- 加入时班级分组（快照，BR05） ----------
INSERT INTO course_group (group_id, course_id, class_id, class_name_snapshot, created_at) VALUES
('grp_01a', 'crs_01', 'cls_01', '2026计算机应用1班', '2026-09-01 09:00:00'),
('grp_01b', 'crs_01', 'cls_02', '2026计算机应用2班', '2026-09-01 09:10:00'),
('grp_02a', 'crs_02', 'cls_01', '2026计算机应用1班', '2026-09-02 09:20:00'),
('grp_03a', 'crs_03', 'cls_01', '2026计算机应用1班', '2026-09-03 10:10:00'),
('grp_05a', 'crs_05', 'cls_01', '2026计算机应用1班', '2026-09-06 09:40:00');

-- ---------- 成绩单 ----------
INSERT INTO scoresheet (scoresheet_id, course_id, group_id, status, version, confirmed_at, confirmed_by) VALUES
('sh_01a', 'crs_01', 'grp_01a', 'DRAFT',     6, NULL, NULL),
('sh_01b', 'crs_01', 'grp_01b', 'DRAFT',     3, NULL, NULL),
('sh_02a', 'crs_02', 'grp_02a', 'DRAFT',     2, NULL, NULL),
('sh_03a', 'crs_03', 'grp_03a', 'CONFIRMED', 5, '2026-09-27 15:42:00', 't_02'),
('sh_05a', 'crs_05', 'grp_05a', 'CONFIRMED', 2, '2026-09-20 10:00:00', 't_02');

-- ---------- 课程成员（joined_class_* 为加入时快照） ----------
INSERT INTO course_member (course_id, student_id, group_id, joined_class_id, joined_class_name, joined_at) VALUES
('crs_01', 'stu_0101', 'grp_01a', 'cls_01', '2026计算机应用1班', '2026-09-01 09:00:00'),
('crs_01', 'stu_0102', 'grp_01a', 'cls_01', '2026计算机应用1班', '2026-09-01 09:00:00'),
('crs_01', 'stu_0103', 'grp_01a', 'cls_01', '2026计算机应用1班', '2026-09-01 09:00:00'),
('crs_01', 'stu_0104', 'grp_01a', 'cls_01', '2026计算机应用1班', '2026-09-01 09:00:00'),
('crs_01', 'stu_0201', 'grp_01b', 'cls_02', '2026计算机应用2班', '2026-09-01 09:10:00'),
('crs_01', 'stu_0202', 'grp_01b', 'cls_02', '2026计算机应用2班', '2026-09-01 09:10:00'),
('crs_01', 'stu_0203', 'grp_01b', 'cls_02', '2026计算机应用2班', '2026-09-01 09:10:00'),
('crs_01', 'stu_0204', 'grp_01b', 'cls_02', '2026计算机应用2班', '2026-09-01 09:10:00'),
('crs_02', 'stu_0101', 'grp_02a', 'cls_01', '2026计算机应用1班', '2026-09-02 09:20:00'),
('crs_02', 'stu_0102', 'grp_02a', 'cls_01', '2026计算机应用1班', '2026-09-02 09:20:00'),
('crs_02', 'stu_0103', 'grp_02a', 'cls_01', '2026计算机应用1班', '2026-09-02 09:20:00'),
('crs_02', 'stu_0104', 'grp_02a', 'cls_01', '2026计算机应用1班', '2026-09-02 09:20:00'),
('crs_03', 'stu_0101', 'grp_03a', 'cls_01', '2026计算机应用1班', '2026-09-03 10:10:00'),
('crs_03', 'stu_0105', 'grp_03a', 'cls_01', '2026计算机应用1班', '2026-09-03 10:10:00'),
('crs_03', 'stu_0106', 'grp_03a', 'cls_01', '2026计算机应用1班', '2026-09-03 10:10:00'),
('crs_05', 'stu_0101', 'grp_05a', 'cls_01', '2026计算机应用1班', '2026-09-06 09:40:00');

-- ---------- 分数（NULL = 未录入，≠ 0 分） ----------
INSERT INTO score (scoresheet_id, student_id, score, updated_at) VALUES
('sh_01a', 'stu_0101', NULL, '2026-09-27 14:00:00'),
('sh_01a', 'stu_0102', 0.0,  '2026-09-27 14:00:00'),
('sh_01a', 'stu_0103', 59.9, '2026-09-27 14:00:00'),
('sh_01a', 'stu_0104', 60.0, '2026-09-27 14:00:00'),
('sh_01b', 'stu_0201', NULL, '2026-09-27 14:10:00'),
('sh_01b', 'stu_0202', 75.5, '2026-09-27 14:10:00'),
('sh_01b', 'stu_0203', 88.0, '2026-09-27 14:10:00'),
('sh_01b', 'stu_0204', 45.0, '2026-09-27 14:10:00'),
('sh_02a', 'stu_0101', NULL, '2026-09-27 14:20:00'),
('sh_02a', 'stu_0102', 0.0,  '2026-09-27 14:20:00'),
('sh_02a', 'stu_0103', 59.9, '2026-09-27 14:20:00'),
('sh_02a', 'stu_0104', 60.0, '2026-09-27 14:20:00'),
('sh_03a', 'stu_0101', 42.0, '2026-09-27 15:42:00'),
('sh_03a', 'stu_0105', 90.5, '2026-09-27 15:42:00'),
('sh_03a', 'stu_0106', 77.0, '2026-09-27 15:42:00'),
('sh_05a', 'stu_0101', 0.0,  '2026-09-20 10:00:00');

-- ============================================================
-- 与设计稿的一处已知差异（须知）
-- ------------------------------------------------------------
-- P6 的样例 E6-2.ok 里，张伟在 crs_02 显示 88.5 / 已通过；
-- 但 _seed.json 里 sh_02a 是草稿（confirmed=false）。本工程以 _seed.json 为准，
-- 因此学生侧 crs_02 显示「未公布」——这恰好也是 BR15 的正确表现。
-- 若要复现 E6-2.ok 的「已通过」样例，执行：
--   UPDATE scoresheet SET status='CONFIRMED', confirmed_at='2026-09-27 15:42:00',
--          confirmed_by='t_02' WHERE scoresheet_id='sh_02a';
--   UPDATE score SET score=88.5 WHERE scoresheet_id='sh_02a' AND student_id='stu_0101';
-- 注意：这样做会改变 P3 里 crs_02 的三项统计（未录入 1→0、不及格 2→1）。
-- ============================================================

-- ---------- 已公布课程的教学评语 ----------
INSERT INTO grade_feedback (scoresheet_id, student_id, note, version) VALUES
('sh_03a', 'stu_0101', '请用例子说明主键和外键的区别，并画一张表关系图。', 1);

-- ---------- 业务 ID 序号（next_val = 已用到的编号） ----------
INSERT INTO id_seq (seq_name, next_val) VALUES
('course', 5), ('class', 4), ('group', 5), ('scoresheet', 5);

-- Teaching sample.
INSERT INTO campus_admin(admin_id,login_name,name,password) VALUES ('adm_01','admin01','林知夏','$argon2id$v=19$m=19456,t=2,p=1$FpADy5JT/5U3TgoLsAWtOA$rPIFxk9EyPjLP+Tx8zGV+JerzXo9jVPpmhQmGatULwM');
INSERT INTO campus_term(term_id,title,starts_on,ends_on) VALUES ('term_autumn','2026 秋季学期','2026-09-01','2027-01-31');
INSERT INTO campus_offering(course_id,term_id,subject_code,credits,capacity) VALUES
('crs_01','term_autumn','JAVA2026A',4,80),
('crs_02','term_autumn','WEB-101',3,80),
('crs_03','term_autumn','DB-201',3,80);
INSERT INTO campus_program(class_id,faculty,major,entry_year) VALUES ('cls_01','计算机系','计算机应用',2026),('cls_02','计算机系','计算机应用',2026);
INSERT INTO campus_room(room_id,name,capacity) VALUES ('rm_a','明德楼 302',90),('rm_b','知行楼 201',80);
INSERT INTO campus_session(session_id,course_id,room_id,kind,session_date,starts_at,ends_at) VALUES
('class_01','crs_01','rm_a','CLASS','2026-12-14','09:00:00','10:30:00'),
('class_02','crs_02','rm_b','CLASS','2026-12-15','14:00:00','15:30:00'),
('exam_01','crs_01','rm_a','EXAM','2027-01-08','09:00:00','11:00:00');
INSERT INTO result_required(class_id,subject_code,course_name,credits,created_by,created_at)
VALUES ('cls_01','DB-201','数据库应用',3,'adm_01','2026-09-01 09:00:00');
