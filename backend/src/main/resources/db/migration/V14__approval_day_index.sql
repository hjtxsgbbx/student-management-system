-- D is a single date, W a weekly start. Keep unknown formats in the Java validation path.
-- Guard JSON_VALID itself against excessive nesting, even for preexisting damaged rows.
CREATE INDEX idx_approval_day ON academic_request ((
    CAST(CASE
        WHEN CHAR_LENGTH(proposed_slot)-CHAR_LENGTH(REPLACE(REPLACE(proposed_slot,'[',''),'{',''))>=100 THEN '?'
        WHEN JSON_VALID(proposed_slot) THEN CASE
            WHEN CHAR_LENGTH(JSON_VALUE(proposed_slot,'$.date'))=10 AND JSON_VALUE(proposed_slot,'$.date') LIKE '____-__-__'
                THEN CONCAT('D',JSON_VALUE(proposed_slot,'$.date'))
            WHEN CHAR_LENGTH(JSON_VALUE(proposed_slot,'$.firstDate'))=10 AND JSON_VALUE(proposed_slot,'$.firstDate') LIKE '____-__-__'
                THEN CONCAT('W',JSON_VALUE(proposed_slot,'$.firstDate'))
            ELSE '?' END
        ELSE '?' END AS CHAR(11) CHARACTER SET utf8mb4)
));
