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

-- Repair former members' leave requests from releases that retained them on the live roster.
-- Never rewrite a frozen roll call. Keep the original lesson details even if it is later moved.
INSERT INTO campus_leave_archive
    (session_id, student_id, version, student_name, sno, session_date, starts_at, ends_at,
     room_id, leave_status, leave_reason, reviewed_by, cancelled_by, cancelled_at)
SELECT a.session_id, a.student_id, a.version, a.student_name, a.sno, s.session_date, s.starts_at, s.ends_at,
       s.room_id, a.leave_status, a.leave_reason, a.reviewed_by, 'migration-v7', CURRENT_TIMESTAMP(6)
FROM campus_attendance a JOIN campus_session s ON s.session_id=a.session_id
LEFT JOIN course_member m ON m.course_id=s.course_id AND m.student_id=a.student_id
LEFT JOIN campus_leave_archive v ON v.session_id=a.session_id AND v.student_id=a.student_id AND v.version=a.version
WHERE s.roll_taken=0 AND a.leave_status IS NOT NULL AND m.student_id IS NULL AND v.version IS NULL;

DELETE a FROM campus_attendance a
JOIN campus_leave_archive v ON v.session_id=a.session_id AND v.student_id=a.student_id AND v.version=a.version
JOIN campus_session s ON s.session_id=a.session_id
WHERE s.roll_taken=0 AND v.cancelled_by='migration-v7';
