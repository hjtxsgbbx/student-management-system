-- Fixed-window authentication attempts and one active recovery code per account.
-- Times are epoch milliseconds. Only digests are stored.
CREATE TABLE IF NOT EXISTS auth_attempt (
    bucket_hash CHAR(64) PRIMARY KEY,
    attempts INT NOT NULL,
    expires_at BIGINT NOT NULL,
    INDEX idx_auth_attempt_expiry (expires_at)
);

CREATE TABLE IF NOT EXISTS account_recovery (
    role VARCHAR(16) NOT NULL,
    user_id VARCHAR(32) NOT NULL,
    code_hash CHAR(64) NOT NULL,
    expires_at BIGINT NOT NULL,
    PRIMARY KEY (role, user_id),
    INDEX idx_account_recovery_expiry (expires_at)
);
