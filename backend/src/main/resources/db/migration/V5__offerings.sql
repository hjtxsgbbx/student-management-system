-- V3 named the unique index after its first column. Keep a covering index for
-- the term FK and enrollment checks, while allowing separately taught sections.
ALTER TABLE campus_offering
    ADD INDEX idx_offering_term_subject (term_id,subject_code),
    DROP INDEX term_id,
    ADD COLUMN add_opens_on DATE NULL,
    ADD COLUMN add_closes_on DATE NULL,
    ADD COLUMN drop_closes_on DATE NULL,
    ADD COLUMN revision INT NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_offering_add CHECK (add_opens_on <= add_closes_on),
    ADD CONSTRAINT ck_offering_drop CHECK (add_opens_on <= drop_closes_on);
