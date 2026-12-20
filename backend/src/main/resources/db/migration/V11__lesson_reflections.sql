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
