-- ============================================================
-- 学生管理系统 · 建表脚本（MySQL 8）
-- 设计依据：系统页面设计详情/mock/_seed.json 的实体与 globalRules
-- 命名：所有主键为字符串（设计稿约定「所有 ID 对外输出字符串」）
-- 注意：本文件与 src/main/resources/db/h2/schema.sql 保持同一 DDL，
--       改字段时两处同步（H2 版没有 ENGINE 子句）。
-- ============================================================

-- 教师（登录账号）
CREATE TABLE IF NOT EXISTS teacher (
  teacher_id   VARCHAR(32)  NOT NULL,
  login_name   VARCHAR(64)  NOT NULL,
  name         VARCHAR(64)  NOT NULL,
  password     VARCHAR(255) NOT NULL,
  department   VARCHAR(64)  NULL,
  created_at   DATETIME     NOT NULL,
  PRIMARY KEY (teacher_id),
  CONSTRAINT uk_teacher_login UNIQUE (login_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 班级（共享目录：全体教师共同维护，BR01／BR02）
CREATE TABLE IF NOT EXISTS school_class (
  class_id     VARCHAR(32)  NOT NULL,
  name         VARCHAR(100) NOT NULL,
  created_at   DATETIME     NOT NULL,
  PRIMARY KEY (class_id),
  CONSTRAINT uk_class_name UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 学生档案 + 学生账号（E4-6 要求「账号与档案一起成功或一起失败」，BR04）
CREATE TABLE IF NOT EXISTS student (
  student_id   VARCHAR(32)  NOT NULL,
  sno          VARCHAR(32)  NOT NULL,
  name         VARCHAR(64)  NOT NULL,
  class_id     VARCHAR(32)  NULL,
  login_name   VARCHAR(64)  NULL,   -- NULL = 档案已建但学生还没注册
  password     VARCHAR(255) NULL,
  created_at   DATETIME     NOT NULL,
  PRIMARY KEY (student_id),
  CONSTRAINT uk_student_sno UNIQUE (sno),
  CONSTRAINT uk_student_login UNIQUE (login_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 课程（code 与 name 创建后不可修改，BR07 / Q01 未决不出入口）
CREATE TABLE IF NOT EXISTS course (
  course_id         VARCHAR(32)  NOT NULL,
  code              VARCHAR(20)  NOT NULL,
  name              VARCHAR(100) NOT NULL,
  owner_teacher_id  VARCHAR(32)  NOT NULL,
  created_at        DATETIME     NOT NULL,
  PRIMARY KEY (course_id),
  CONSTRAINT uk_course_code UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 加入时的班级分组（快照：学生转班后分组不变，BR05）
CREATE TABLE IF NOT EXISTS course_group (
  group_id            VARCHAR(32)  NOT NULL,
  course_id           VARCHAR(32)  NOT NULL,
  class_id            VARCHAR(32)  NOT NULL,
  class_name_snapshot VARCHAR(100) NOT NULL,
  created_at          DATETIME     NOT NULL,
  PRIMARY KEY (group_id),
  CONSTRAINT uk_group_course_class UNIQUE (course_id, class_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 成绩单（与分组 1:1；status=CONFIRMED 后整班永久只读，BR10）
CREATE TABLE IF NOT EXISTS scoresheet (
  scoresheet_id VARCHAR(32) NOT NULL,
  course_id     VARCHAR(32) NOT NULL,
  group_id      VARCHAR(32) NOT NULL,
  status        VARCHAR(16) NOT NULL,
  version       INT         NOT NULL,
  confirmed_at  DATETIME    NULL,
  confirmed_by  VARCHAR(32) NULL,
  PRIMARY KEY (scoresheet_id),
  CONSTRAINT uk_sheet_group UNIQUE (group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 课程成员（joined_class_* 是加入时的快照，BR05）
CREATE TABLE IF NOT EXISTS course_member (
  course_id         VARCHAR(32)  NOT NULL,
  student_id        VARCHAR(32)  NOT NULL,
  group_id          VARCHAR(32)  NOT NULL,
  joined_class_id   VARCHAR(32)  NOT NULL,
  joined_class_name VARCHAR(100) NOT NULL,
  joined_at         DATETIME     NOT NULL,
  PRIMARY KEY (course_id, student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分数：score 为 NULL 表示「未录入」，与 0 分是两种不同的事实（BR08）
CREATE TABLE IF NOT EXISTS score (
  scoresheet_id VARCHAR(32)  NOT NULL,
  student_id    VARCHAR(32)  NOT NULL,
  score         DECIMAL(4,1) NULL,
  updated_at    DATETIME     NOT NULL,
  PRIMARY KEY (scoresheet_id, student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 教师反馈独立于不可修改的已确认分数。现有数据库可安全重跑本 DDL 添加新表。
CREATE TABLE IF NOT EXISTS grade_feedback (
  scoresheet_id VARCHAR(32) NOT NULL,
  student_id VARCHAR(32) NOT NULL,
  note VARCHAR(240) NOT NULL,
  version INT NOT NULL,
  PRIMARY KEY (scoresheet_id, student_id),
  FOREIGN KEY (scoresheet_id, student_id) REFERENCES score(scoresheet_id, student_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 业务 ID 序号表：给 course / class / group / scoresheet 发号。
-- 为什么不用「读最大值 + 1」：并发创建时大家都读到同一个 max，算出同一个号，撞主键。
-- 这里靠 UPDATE ... SET next_val = next_val + 1 的行锁把发号串行化。
CREATE TABLE IF NOT EXISTS id_seq (
  seq_name VARCHAR(32) NOT NULL,
  next_val INT         NOT NULL,
  PRIMARY KEY (seq_name)
);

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
