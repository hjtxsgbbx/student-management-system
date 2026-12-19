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
