-- MySQL 8. Read only. Optionally set @sms_upgrade_cutoff to the last pre-upgrade
-- local timestamp in this session. Without it, scan all tickets, including blocked ones.
-- SAME_SECOND requires independent evidence. It is not a finding of identity reuse.
SELECT w.ticket, w.course_id, w.student_id, w.queued_at, s.created_at,
       (w.blocked_reason IS NOT NULL) AS already_blocked,
       CASE WHEN s.student_id IS NULL THEN 'MISSING_PROFILE'
            WHEN w.queued_at < s.created_at THEN 'BEFORE_PROFILE'
            ELSE 'SAME_SECOND' END AS review_reason
FROM campus_waitlist w
LEFT JOIN student s ON s.student_id = w.student_id
WHERE (@sms_upgrade_cutoff IS NULL OR w.queued_at <= @sms_upgrade_cutoff)
  AND (s.student_id IS NULL OR w.queued_at <= s.created_at)
ORDER BY w.ticket;
