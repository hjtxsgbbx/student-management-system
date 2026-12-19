-- Keep the event history when the underlying teaching record is removed.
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
