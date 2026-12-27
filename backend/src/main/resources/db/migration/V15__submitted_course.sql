-- Preserve pre-upgrade requests verbatim. Display summaries cannot be parsed reliably.
ALTER TABLE academic_request
    ADD COLUMN submitted_name VARCHAR(100) NULL,
    ADD COLUMN submitted_code VARCHAR(20) NULL;
