CREATE TABLE IF NOT EXISTS schedule_log_ref (
    event_id VARCHAR(32) NOT NULL,
    ref_kind CHAR(1) NOT NULL,
    ref_id VARCHAR(32) NOT NULL,
    PRIMARY KEY (ref_kind,ref_id,event_id),
    INDEX idx_schedule_log_event (event_id),
    FOREIGN KEY (event_id) REFERENCES campus_log(event_id) ON DELETE CASCADE,
    CHECK (ASCII(ref_kind) IN (ASCII('S'),ASCII('A')))
);

-- Match the complete V12 format used by OfficeQueries, including case and final
-- whitespace. The sentinel prevents ICU's $ from matching before a final newline.
INSERT INTO schedule_log_ref (event_id,ref_kind,ref_id)
WITH RECURSIVE candidates AS (
    SELECT event_id,
           SUBSTRING_INDEX(SUBSTRING_INDEX(details,'申请号=',-1),' | ',1) AS application_id,
           SUBSTRING_INDEX(details,'课次=',-1) AS session_ids
    FROM campus_log
    WHERE CAST(event_id AS BINARY) = CAST(SUBSTRING(details,5,32) AS BINARY)
      AND REGEXP_LIKE(CONCAT(details,'#'),
          '^请求号=[0-9a-f]{32} [|] 申请号=(-|[0-9a-f]{32}) [|] 类型=(CLASS|EXAM) [|] 课次=[0-9a-f]{32}(,[0-9a-f]{32}){0,99}#$', 'c')
      -- Java's dot accepts vertical tab and form feed, unlike MySQL's ICU dot.
      AND REGEXP_LIKE(CONCAT(actor,'#'),
          CONCAT('^(ADMIN|TEACHER) · (.|[', CHAR(11,12 USING utf8mb4), ']){1,32}#$'), 'c')
      AND (
          (CAST(action_name AS BINARY) = CAST('直接排课' AS BINARY)
           AND LOCATE('申请号=-',details) > 0)
          OR
          (CAST(action_name AS BINARY) = CAST('批准补课' AS BINARY)
           AND LEFT(actor,5) = 'ADMIN'
           AND LOCATE('申请号=-',details) = 0 AND LOCATE('类型=CLASS',details) > 0)
      )
), sessions AS (
    -- Every token is exactly 32 characters. Never interpret log text as JSON.
    SELECT event_id, application_id, LEFT(session_ids,32) AS session_id,
           SUBSTRING(session_ids,34) AS remaining
    FROM candidates
    UNION ALL
    SELECT event_id, application_id, LEFT(remaining,32), SUBSTRING(remaining,34)
    FROM sessions WHERE CHAR_LENGTH(remaining) > 0
), valid_batches AS (
    SELECT event_id, application_id
    FROM sessions
    GROUP BY event_id, application_id
    HAVING COUNT(*) = COUNT(DISTINCT session_id)
)
SELECT s.event_id, 'S', s.session_id
FROM sessions s JOIN valid_batches b ON b.event_id = s.event_id
UNION ALL
SELECT event_id, 'A', application_id FROM valid_batches WHERE application_id <> '-';
