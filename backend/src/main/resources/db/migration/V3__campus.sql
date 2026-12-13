ALTER TABLE auth_session DROP CHECK ck_auth_session_role;
ALTER TABLE auth_session ADD CONSTRAINT ck_auth_session_role CHECK (role IN ('TEACHER', 'STUDENT', 'ADMIN'));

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
    UNIQUE (term_id,subject_code),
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
    details VARCHAR(500) NOT NULL,
    created_at DATETIME(6) NOT NULL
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
