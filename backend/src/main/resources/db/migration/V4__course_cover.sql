-- NULL keeps the original title-based illustration on existing courses.
ALTER TABLE course ADD COLUMN cover_key VARCHAR(64) NULL;
ALTER TABLE course ADD COLUMN cover_revision INT NOT NULL DEFAULT 0;
