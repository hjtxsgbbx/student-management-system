-- 可选：MySQL 侧二级索引（H2 版不需要，表太小）
CREATE INDEX idx_student_class ON student (class_id);
CREATE INDEX idx_member_group ON course_member (group_id);
CREATE INDEX idx_group_course ON course_group (course_id);
CREATE INDEX idx_sheet_course ON scoresheet (course_id);
CREATE INDEX idx_course_owner ON course (owner_teacher_id);
