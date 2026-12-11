-- Additive upgrade from the unchanged 16c5c41 V1 (or an explicitly baselined legacy DB).
-- No demo users, passwords, classes, courses or grades are inserted here.
-- MySQL DDL commits implicitly. Stop writers and take a verified backup first.
ALTER TABLE teacher MODIFY COLUMN password VARCHAR(255) NOT NULL;
ALTER TABLE student MODIFY COLUMN password VARCHAR(255) NULL;

-- Only a digest of the Bearer token is persisted. Times are epoch milliseconds.
CREATE TABLE IF NOT EXISTS auth_session (
  session_id          VARCHAR(32) NOT NULL,
  token_hash          CHAR(64) NOT NULL,
  user_id             VARCHAR(32) NOT NULL,
  role                VARCHAR(16) NOT NULL,
  created_at          BIGINT NOT NULL,
  last_seen_at        BIGINT NOT NULL,
  expires_at          BIGINT NOT NULL,
  absolute_expires_at BIGINT NOT NULL,
  PRIMARY KEY (session_id),
  CONSTRAINT uk_auth_session_token UNIQUE (token_hash),
  CONSTRAINT ck_auth_session_role CHECK (role IN ('TEACHER', 'STUDENT')),
  INDEX idx_auth_session_user (user_id, role, created_at, session_id),
  INDEX idx_auth_session_expiry (expires_at),
  INDEX idx_auth_session_absolute_expiry (absolute_expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Canonical grade-audit DDL: keep the MySQL/H2 schemas and Flyway V2 in sync.
-- No cascading foreign keys: snapshots remain after membership/directory removal.
CREATE TABLE IF NOT EXISTS grade_audit_event (
  event_id VARCHAR(32) NOT NULL PRIMARY KEY,
  request_id VARCHAR(32) NOT NULL,
  action VARCHAR(32) NOT NULL,
  course_id VARCHAR(32) NOT NULL,
  course_code VARCHAR(20) NOT NULL,
  course_name VARCHAR(100) NOT NULL,
  group_id VARCHAR(32) NOT NULL,
  class_id VARCHAR(32) NOT NULL,
  class_name VARCHAR(100) NOT NULL,
  scoresheet_id VARCHAR(32) NOT NULL,
  student_id VARCHAR(32) NULL,
  sno VARCHAR(32) NULL,
  student_name VARCHAR(64) NULL,
  actor_id VARCHAR(32) NOT NULL,
  actor_name VARCHAR(64) NOT NULL,
  before_score DECIMAL(4,1) NULL,
  after_score DECIMAL(4,1) NULL,
  before_note VARCHAR(240) NULL,
  after_note VARCHAR(240) NULL,
  from_version INT NOT NULL,
  to_version INT NOT NULL,
  recorded_at DATETIME(6) NOT NULL,
  CONSTRAINT ck_grade_audit_action CHECK (action IN ('SCORE_CHANGED', 'SHEET_PUBLISHED', 'FEEDBACK_CHANGED')),
  CONSTRAINT ck_grade_audit_version CHECK (from_version >= 0 AND to_version = from_version + 1),
  INDEX idx_grade_audit_course_time (course_id, recorded_at, event_id),
  INDEX idx_grade_audit_course_action_time (course_id, action, recorded_at, event_id),
  INDEX idx_grade_audit_request (request_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Legacy installations may already have the optional 03-indexes-mysql.sql indexes.
-- Check by name before creating them; preflight must also check their column definitions.
SET @folio_index_ddl = (
  SELECT IF(COUNT(*) = 0, 'CREATE INDEX idx_student_class ON student (class_id)', 'SELECT 1')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'student' AND index_name = 'idx_student_class'
);
PREPARE folio_index_stmt FROM @folio_index_ddl;
EXECUTE folio_index_stmt;
DEALLOCATE PREPARE folio_index_stmt;

SET @folio_index_ddl = (
  SELECT IF(COUNT(*) = 0, 'CREATE INDEX idx_member_group ON course_member (group_id)', 'SELECT 1')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'course_member' AND index_name = 'idx_member_group'
);
PREPARE folio_index_stmt FROM @folio_index_ddl;
EXECUTE folio_index_stmt;
DEALLOCATE PREPARE folio_index_stmt;

SET @folio_index_ddl = (
  SELECT IF(COUNT(*) = 0, 'CREATE INDEX idx_group_course ON course_group (course_id)', 'SELECT 1')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'course_group' AND index_name = 'idx_group_course'
);
PREPARE folio_index_stmt FROM @folio_index_ddl;
EXECUTE folio_index_stmt;
DEALLOCATE PREPARE folio_index_stmt;

SET @folio_index_ddl = (
  SELECT IF(COUNT(*) = 0, 'CREATE INDEX idx_sheet_course ON scoresheet (course_id)', 'SELECT 1')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'scoresheet' AND index_name = 'idx_sheet_course'
);
PREPARE folio_index_stmt FROM @folio_index_ddl;
EXECUTE folio_index_stmt;
DEALLOCATE PREPARE folio_index_stmt;

SET @folio_index_ddl = (
  SELECT IF(COUNT(*) = 0, 'CREATE INDEX idx_course_owner ON course (owner_teacher_id)', 'SELECT 1')
  FROM information_schema.statistics
  WHERE table_schema = DATABASE() AND table_name = 'course' AND index_name = 'idx_course_owner'
);
PREPARE folio_index_stmt FROM @folio_index_ddl;
EXECUTE folio_index_stmt;
DEALLOCATE PREPARE folio_index_stmt;

-- Operational ID counters, not teaching seed data. New databases need all four rows.
-- Existing rows and their values are preserved, including values above today's maximum ID.
-- Missing rows on a legacy database are initialized from its real numeric ID prefix.
INSERT INTO id_seq (seq_name, next_val)
SELECT 'course', current_ids.maximum_id
FROM (
  SELECT COALESCE(MAX(CAST(REGEXP_SUBSTR(SUBSTRING(course_id, 5), '^[0-9]+') AS UNSIGNED)), 0) AS maximum_id
  FROM course
) current_ids
WHERE NOT EXISTS (SELECT 1 FROM id_seq WHERE seq_name = 'course');

INSERT INTO id_seq (seq_name, next_val)
SELECT 'class', current_ids.maximum_id
FROM (
  SELECT COALESCE(MAX(CAST(REGEXP_SUBSTR(SUBSTRING(class_id, 5), '^[0-9]+') AS UNSIGNED)), 0) AS maximum_id
  FROM school_class
) current_ids
WHERE NOT EXISTS (SELECT 1 FROM id_seq WHERE seq_name = 'class');

INSERT INTO id_seq (seq_name, next_val)
SELECT 'group', current_ids.maximum_id
FROM (
  SELECT COALESCE(MAX(CAST(REGEXP_SUBSTR(SUBSTRING(group_id, 5), '^[0-9]+') AS UNSIGNED)), 0) AS maximum_id
  FROM course_group
) current_ids
WHERE NOT EXISTS (SELECT 1 FROM id_seq WHERE seq_name = 'group');

INSERT INTO id_seq (seq_name, next_val)
SELECT 'scoresheet', current_ids.maximum_id
FROM (
  SELECT COALESCE(MAX(CAST(REGEXP_SUBSTR(SUBSTRING(scoresheet_id, 4), '^[0-9]+') AS UNSIGNED)), 0) AS maximum_id
  FROM scoresheet
) current_ids
WHERE NOT EXISTS (SELECT 1 FROM id_seq WHERE seq_name = 'scoresheet');
