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
