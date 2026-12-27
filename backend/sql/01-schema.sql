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

-- 课程。归入学期后 code 为内部编号，展示和检索使用 campus_offering.subject_code。
CREATE TABLE IF NOT EXISTS course (
  course_id         VARCHAR(32)  NOT NULL,
  code              VARCHAR(20)  NOT NULL,
  name              VARCHAR(100) NOT NULL,
  owner_teacher_id  VARCHAR(32)  NOT NULL,
  created_at        DATETIME     NOT NULL,
  cover_key         VARCHAR(64)  NULL,
  cover_revision    INT          NOT NULL DEFAULT 0,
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
  CONSTRAINT ck_auth_session_role CHECK (role IN ('TEACHER', 'STUDENT', 'ADMIN')),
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

-- Campus workspace (V3)
-- Shared transaction lock for roster, schedule and ownership changes.
CREATE TABLE IF NOT EXISTS campus_mutex (
    id INT NOT NULL PRIMARY KEY
);
INSERT INTO campus_mutex (id) SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM campus_mutex WHERE id=1);

CREATE TABLE IF NOT EXISTS campus_admin (
    admin_id VARCHAR(32) NOT NULL PRIMARY KEY,
    login_name VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(64) NOT NULL,
    password VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS campus_hold (
    teacher_id VARCHAR(32) NOT NULL PRIMARY KEY,
    disabled_at DATETIME NOT NULL,
    FOREIGN KEY (teacher_id) REFERENCES teacher(teacher_id)
);

CREATE TABLE IF NOT EXISTS campus_term (
    term_id VARCHAR(32) NOT NULL PRIMARY KEY,
    title VARCHAR(60) NOT NULL UNIQUE,
    starts_on DATE NOT NULL,
    ends_on DATE NOT NULL,
    CHECK (starts_on <= ends_on)
);

CREATE TABLE IF NOT EXISTS campus_offering (
    course_id VARCHAR(32) NOT NULL PRIMARY KEY,
    term_id VARCHAR(32) NOT NULL,
    subject_code VARCHAR(32) NOT NULL,
    credits DECIMAL(5,1) NOT NULL,
    capacity INT NOT NULL,
    add_opens_on DATE NULL,
    add_closes_on DATE NULL,
    drop_closes_on DATE NULL,
    revision INT NOT NULL DEFAULT 0,
    INDEX idx_offering_term_subject (term_id,subject_code),
    CONSTRAINT ck_offering_add CHECK (add_opens_on <= add_closes_on),
    CONSTRAINT ck_offering_drop CHECK (add_opens_on <= drop_closes_on),
    FOREIGN KEY (course_id) REFERENCES course(course_id) ON DELETE CASCADE,
    FOREIGN KEY (term_id) REFERENCES campus_term(term_id),
    CHECK (capacity > 0 AND credits > 0)
);

CREATE TABLE IF NOT EXISTS campus_notice (
    notice_id VARCHAR(32) NOT NULL PRIMARY KEY,
    recipient VARCHAR(32) NOT NULL,
    recipient_role VARCHAR(16) NOT NULL,
    summary VARCHAR(500) NOT NULL,
    tab_name VARCHAR(32) NOT NULL,
    event_key VARCHAR(150) NOT NULL,
    sent_at DATETIME(6) NOT NULL,
    seen_at DATETIME(6) NULL,
    UNIQUE (recipient,recipient_role,event_key)
);

CREATE TABLE IF NOT EXISTS campus_program (
    class_id VARCHAR(32) NOT NULL PRIMARY KEY,
    faculty VARCHAR(80) NOT NULL,
    major VARCHAR(80) NOT NULL,
    entry_year INT NOT NULL,
    FOREIGN KEY (class_id) REFERENCES school_class(class_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS campus_transfer (
    transfer_id VARCHAR(32) NOT NULL PRIMARY KEY,
    student_id VARCHAR(32) NOT NULL,
    old_class VARCHAR(100) NULL,
    new_class VARCHAR(100) NOT NULL,
    reason VARCHAR(240) NOT NULL,
    actor VARCHAR(100) NOT NULL,
    effective_on DATE NOT NULL,
    recorded_at DATETIME(6) NOT NULL
);

CREATE TABLE IF NOT EXISTS campus_log (
    event_id VARCHAR(32) NOT NULL PRIMARY KEY,
    actor VARCHAR(100) NOT NULL,
    action_name VARCHAR(60) NOT NULL,
    details VARCHAR(4096) NOT NULL,
    created_at DATETIME(6) NOT NULL
);

CREATE TABLE IF NOT EXISTS schedule_log_ref (
    event_id VARCHAR(32) NOT NULL,
    ref_kind CHAR(1) NOT NULL,
    ref_id VARCHAR(32) NOT NULL,
    PRIMARY KEY (ref_kind,ref_id,event_id),
    INDEX idx_schedule_log_event (event_id),
    FOREIGN KEY (event_id) REFERENCES campus_log(event_id) ON DELETE CASCADE,
    CHECK (ASCII(ref_kind) IN (ASCII('S'),ASCII('A')))
);

CREATE TABLE IF NOT EXISTS campus_room (
    room_id VARCHAR(32) NOT NULL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    capacity INT NOT NULL CHECK (capacity > 0)
);

CREATE TABLE IF NOT EXISTS campus_session (
    session_id VARCHAR(32) NOT NULL PRIMARY KEY,
    course_id VARCHAR(32) NOT NULL,
    room_id VARCHAR(32) NOT NULL,
    kind VARCHAR(12) NOT NULL,
    session_date DATE NOT NULL,
    starts_at TIME NOT NULL,
    ends_at TIME NOT NULL,
    version INT NOT NULL DEFAULT 1,
    roll_taken INT NOT NULL DEFAULT 0,
    CHECK (kind IN ('CLASS','EXAM')),
    CHECK (starts_at < ends_at),
    FOREIGN KEY (course_id) REFERENCES course(course_id),
    FOREIGN KEY (room_id) REFERENCES campus_room(room_id),
    UNIQUE (course_id, session_date, starts_at),
    UNIQUE (room_id, session_date, starts_at)
);

CREATE TABLE IF NOT EXISTS campus_attendance (
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    student_name VARCHAR(64) NULL,
    sno VARCHAR(32) NULL,
    mark VARCHAR(16) NOT NULL DEFAULT 'UNMARKED',
    version INT NOT NULL DEFAULT 1,
    leave_status VARCHAR(16) NULL,
    leave_reason VARCHAR(240) NULL,
    reviewed_by VARCHAR(32) NULL,
    PRIMARY KEY (session_id,student_id),
    FOREIGN KEY (session_id) REFERENCES campus_session(session_id),
    CHECK (mark IN ('UNMARKED','PRESENT','ABSENT','LEAVE'))
);

CREATE TABLE IF NOT EXISTS campus_attendance_change (
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    version INT NOT NULL,
    old_mark VARCHAR(16) NOT NULL,
    new_mark VARCHAR(16) NOT NULL,
    reason VARCHAR(240) NOT NULL,
    actor_id VARCHAR(32) NOT NULL,
    changed_at DATETIME NOT NULL,
    PRIMARY KEY (session_id,student_id,version),
    FOREIGN KEY (session_id,student_id) REFERENCES campus_attendance(session_id,student_id)
);

CREATE TABLE IF NOT EXISTS campus_leave_archive (
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    version INT NOT NULL,
    student_name VARCHAR(64) NULL,
    sno VARCHAR(32) NULL,
    session_date DATE NOT NULL,
    starts_at TIME NOT NULL,
    ends_at TIME NOT NULL,
    room_id VARCHAR(32) NOT NULL,
    leave_status VARCHAR(16) NOT NULL,
    leave_reason VARCHAR(240) NULL,
    reviewed_by VARCHAR(32) NULL,
    cancelled_by VARCHAR(32) NOT NULL,
    cancelled_at DATETIME(6) NOT NULL,
    PRIMARY KEY (session_id,student_id,version),
    FOREIGN KEY (session_id) REFERENCES campus_session(session_id)
);

CREATE TABLE IF NOT EXISTS campus_waitlist (
    ticket BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    course_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    queued_at DATETIME NOT NULL,
    blocked_reason VARCHAR(240) NULL,
    UNIQUE (course_id,student_id),
    FOREIGN KEY (course_id) REFERENCES course(course_id)
);
-- A single NULL-able open_slot keeps the history but at most one open application per result.
CREATE TABLE IF NOT EXISTS result_review (
    review_id VARCHAR(32) NOT NULL PRIMARY KEY,
    scoresheet_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    original_score DECIMAL(4,1) NOT NULL,
    question VARCHAR(500) NOT NULL,
    requested_at DATETIME(6) NOT NULL,
    open_slot INT NULL,
    reply VARCHAR(500) NULL,
    replied_by VARCHAR(32) NULL,
    replied_at DATETIME(6) NULL,
    CONSTRAINT uk_result_review_open UNIQUE (scoresheet_id, student_id, open_slot)
);

-- Each approved attempt or correction is append-only. Rejected proposals never affect score.
CREATE TABLE IF NOT EXISTS result_change (
    change_id VARCHAR(32) NOT NULL PRIMARY KEY,
    scoresheet_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    kind VARCHAR(16) NOT NULL,
    original_score DECIMAL(4,1) NULL,
    proposed_score DECIMAL(4,1) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    requested_by VARCHAR(32) NOT NULL,
    requested_at DATETIME(6) NOT NULL,
    open_slot INT NULL,
    status VARCHAR(16) NOT NULL,
    decision VARCHAR(500) NULL,
    decided_by VARCHAR(32) NULL,
    decided_at DATETIME(6) NULL,
    applied_version INT NULL,
    CONSTRAINT uk_result_change_open UNIQUE (scoresheet_id, student_id, open_slot)
);

CREATE TABLE IF NOT EXISTS result_scheme (
    scoresheet_id VARCHAR(32) NOT NULL PRIMARY KEY,
    practice_pct INT NOT NULL,
    routine_pct INT NOT NULL,
    exam_pct INT NOT NULL,
    revision INT NOT NULL,
    saved_by VARCHAR(32) NOT NULL,
    saved_at DATETIME(6) NOT NULL
);

CREATE TABLE IF NOT EXISTS result_component (
    scoresheet_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    exam_state VARCHAR(16) NOT NULL,
    practice_score DECIMAL(4,1) NULL,
    routine_score DECIMAL(4,1) NULL,
    exam_score DECIMAL(4,1) NULL,
    PRIMARY KEY (scoresheet_id, student_id)
);

CREATE TABLE IF NOT EXISTS result_transcript (
    student_id VARCHAR(32) NOT NULL,
    term_id VARCHAR(32) NOT NULL,
    revision INT NOT NULL,
    created_at DATETIME(6) NOT NULL,
    snapshot_json MEDIUMTEXT NOT NULL,
    PRIMARY KEY (student_id, term_id, revision)
);

CREATE TABLE IF NOT EXISTS result_required (
    class_id VARCHAR(32) NOT NULL,
    subject_code VARCHAR(32) NOT NULL,
    course_name VARCHAR(100) NOT NULL,
    credits DECIMAL(5,1) NOT NULL,
    created_by VARCHAR(32) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (class_id, subject_code),
    FOREIGN KEY (class_id) REFERENCES school_class(class_id) ON DELETE CASCADE
);

-- Fixed-window authentication attempts and one active recovery code per account.
-- Times are epoch milliseconds. Only digests are stored.
CREATE TABLE IF NOT EXISTS auth_attempt (
    bucket_hash CHAR(64) PRIMARY KEY,
    attempts INT NOT NULL,
    expires_at BIGINT NOT NULL,
    INDEX idx_auth_attempt_expiry (expires_at)
);

CREATE TABLE IF NOT EXISTS account_recovery (
    role VARCHAR(16) NOT NULL,
    user_id VARCHAR(32) NOT NULL,
    code_hash CHAR(64) NOT NULL,
    expires_at BIGINT NOT NULL,
    PRIMARY KEY (role, user_id),
    INDEX idx_account_recovery_expiry (expires_at)
);

CREATE TABLE IF NOT EXISTS academic_policy (
    term_id VARCHAR(32) NOT NULL,
    cohort VARCHAR(32) NOT NULL DEFAULT '',
    credit_limit DECIMAL(6,2) NULL,
    allow_conflict TINYINT NOT NULL DEFAULT 0,
    require_approval TINYINT NOT NULL DEFAULT 0,
    revision INT NOT NULL,
    PRIMARY KEY (term_id,cohort),
    FOREIGN KEY (term_id) REFERENCES campus_term(term_id),
    CHECK (credit_limit IS NULL OR credit_limit > 0)
);

CREATE TABLE IF NOT EXISTS academic_request (
    request_id VARCHAR(32) PRIMARY KEY,
    kind VARCHAR(16) NOT NULL,
    actor_id VARCHAR(32) NOT NULL,
    actor_role VARCHAR(12) NOT NULL,
    actor_name VARCHAR(100) NOT NULL,
    term_id VARCHAR(32) NOT NULL,
    course_id VARCHAR(32) NULL,
    session_id VARCHAR(32) NULL,
    session_version INT NULL,
    teacher_id VARCHAR(32) NULL,
    amount DECIMAL(6,2) NULL,
    proposed_slot VARCHAR(512) NULL,
    summary VARCHAR(512) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    evidence VARCHAR(500) NULL,
    status VARCHAR(16) NOT NULL,
    version INT NOT NULL,
    open_key VARCHAR(150) NULL UNIQUE,
    teacher_note VARCHAR(500) NULL,
    teacher_at DATETIME NULL,
    decision VARCHAR(500) NULL,
    reviewed_by VARCHAR(32) NULL,
    submitted_at DATETIME NOT NULL,
    decided_at DATETIME NULL,
    submitted_name VARCHAR(100) NULL,
    submitted_code VARCHAR(20) NULL,
    INDEX idx_approval_day ((
        CAST(CASE
            WHEN CHAR_LENGTH(proposed_slot)-CHAR_LENGTH(REPLACE(REPLACE(proposed_slot,'[',''),'{',''))>=100 THEN '?'
            WHEN JSON_VALID(proposed_slot) THEN CASE
                WHEN CHAR_LENGTH(JSON_VALUE(proposed_slot,'$.date'))=10 AND JSON_VALUE(proposed_slot,'$.date') LIKE '____-__-__'
                    THEN CONCAT('D',JSON_VALUE(proposed_slot,'$.date'))
                WHEN CHAR_LENGTH(JSON_VALUE(proposed_slot,'$.firstDate'))=10 AND JSON_VALUE(proposed_slot,'$.firstDate') LIKE '____-__-__'
                    THEN CONCAT('W',JSON_VALUE(proposed_slot,'$.firstDate'))
                ELSE '?' END
            ELSE '?' END AS CHAR(11) CHARACTER SET utf8mb4)
    )),
    FOREIGN KEY (term_id) REFERENCES campus_term(term_id),
    CHECK (kind IN ('DEFER','CREDIT','CONFLICT','MOVE','CANCEL','EXTRA','APPEAL')),
    CHECK (status IN ('TEACHER','OFFICE','APPROVED','REJECTED','WITHDRAWN'))
);

CREATE TABLE IF NOT EXISTS academic_lottery (
    course_id VARCHAR(32) PRIMARY KEY,
    closes_on DATE NOT NULL,
    created_by VARCHAR(32) NOT NULL,
    created_at DATETIME NOT NULL,
    drawn_at DATETIME NULL,
    drawn_by VARCHAR(32) NULL,
    FOREIGN KEY (course_id) REFERENCES campus_offering(course_id)
);

CREATE TABLE IF NOT EXISTS academic_entry (
    course_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    applied_at DATETIME NOT NULL,
    draw_rank INT NULL,
    outcome VARCHAR(16) NOT NULL,
    explanation VARCHAR(240) NULL,
    PRIMARY KEY (course_id,student_id),
    UNIQUE (course_id,draw_rank),
    FOREIGN KEY (course_id) REFERENCES academic_lottery(course_id),
    FOREIGN KEY (student_id) REFERENCES student(student_id),
    CHECK (outcome IN ('APPLIED','ENROLLED','WAITING','INELIGIBLE'))
);

CREATE TABLE IF NOT EXISTS roster_event (
    event_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    request_id VARCHAR(32) NOT NULL,
    event_type VARCHAR(16) NOT NULL,
    actor_role VARCHAR(12) NOT NULL,
    actor_id VARCHAR(32) NOT NULL,
    course_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    INDEX idx_roster_scope (course_id,student_id,event_id),
    INDEX idx_roster_time (created_at,event_id),
    INDEX idx_roster_request (request_id),
    CHECK (event_type IN ('JOINED','LEFT','QUEUED','CANCELLED','PROMOTED','BLOCKED','DRAWN')),
    CHECK (actor_role IN ('ADMIN','TEACHER','STUDENT','SYSTEM'))
);

-- Course cancellations remove the timetable row. Keep the record but require a current
-- session with the original course on every access, including handover and grading.
CREATE TABLE IF NOT EXISTS lesson_page (
    session_id VARCHAR(32) NOT NULL PRIMARY KEY,
    course_id VARCHAR(32) NOT NULL,
    revision INT NOT NULL,
    published_version INT NOT NULL,
    is_published INT NOT NULL,
    draft_body TEXT NULL,
    public_body TEXT NULL,
    reply VARCHAR(600) NOT NULL DEFAULT '',
    INDEX idx_lesson_course (course_id,is_published,session_id),
    CHECK (is_published IN (0,1)),
    CHECK (is_published=0 OR public_body IS NOT NULL)
);

-- Each new admission starts a separate attempt history, even within the same group.
CREATE TABLE IF NOT EXISTS lesson_study (
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    roster_version BIGINT NOT NULL,
    revision INT NOT NULL,
    first_one CHAR(1) NULL,
    last_one CHAR(1) NULL,
    tries_one INT NOT NULL,
    fold_one INT NOT NULL,
    first_two CHAR(1) NULL,
    last_two CHAR(1) NULL,
    tries_two INT NOT NULL,
    fold_two INT NOT NULL,
    draft_text TEXT NOT NULL,
    PRIMARY KEY (session_id,student_id,roster_version),
    FOREIGN KEY (session_id) REFERENCES lesson_page(session_id),
    CHECK (fold_one IN (0,1) AND fold_two IN (0,1))
);

CREATE TABLE IF NOT EXISTS lesson_work (
    work_id VARCHAR(32) NOT NULL PRIMARY KEY,
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    roster_version BIGINT NOT NULL,
    turn_no INT NOT NULL,
    body TEXT NOT NULL,
    submitted_at DATETIME(6) NOT NULL,
    decision VARCHAR(12) NOT NULL,
    feedback VARCHAR(1000) NULL,
    reviewed_at DATETIME(6) NULL,
    reviewer_id VARCHAR(32) NULL,
    UNIQUE (session_id,student_id,roster_version,turn_no),
    INDEX idx_lesson_inbox (session_id,decision,submitted_at),
    FOREIGN KEY (session_id,student_id,roster_version) REFERENCES lesson_study(session_id,student_id,roster_version),
    CHECK (decision IN ('WAITING','RETURNED','ACCEPTED'))
);

-- One optional, independently scheduled practice question for each original question.
CREATE TABLE IF NOT EXISTS lesson_followup (
    session_id VARCHAR(32) NOT NULL,
    question_no INT NOT NULL,
    version INT NOT NULL,
    replied_at DATETIME(6) NOT NULL,
    challenge TEXT NULL,
    delay_days INT NOT NULL,
    opens_at DATETIME(6) NULL,
    PRIMARY KEY (session_id,question_no),
    FOREIGN KEY (session_id) REFERENCES lesson_page(session_id),
    CHECK (question_no IN (1,2)),
    CHECK (delay_days BETWEEN 0 AND 30)
);

-- Missing timestamps on V10 attempts stay unknown. Never infer a date from a timetable.
CREATE TABLE IF NOT EXISTS lesson_reflection (
    session_id VARCHAR(32) NOT NULL,
    student_id VARCHAR(32) NOT NULL,
    roster_version BIGINT NOT NULL,
    question_no INT NOT NULL,
    first_at DATETIME(6) NULL,
    last_at DATETIME(6) NULL,
    folded_at DATETIME(6) NULL,
    first_choice CHAR(1) NULL,
    last_choice CHAR(1) NULL,
    tries INT NOT NULL DEFAULT 0,
    solved_at DATETIME(6) NULL,
    smoothed_at DATETIME(6) NULL,
    PRIMARY KEY (session_id,student_id,roster_version,question_no),
    FOREIGN KEY (session_id,student_id,roster_version) REFERENCES lesson_study(session_id,student_id,roster_version),
    CHECK (question_no IN (1,2)),
    CHECK (tries >= 0)
);

-- Only opaque change counters. Separate rows per recipient and topic, updated in the business transaction.
CREATE TABLE IF NOT EXISTS learning_signal (
    recipient_role VARCHAR(16) NOT NULL,
    recipient_id VARCHAR(32) NOT NULL,
    topic VARCHAR(12) NOT NULL,
    revision BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (recipient_id,recipient_role,topic)
);
