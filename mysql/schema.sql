-- Run in MySQL Workbench or: mysql -u root -p < mysql/schema.sql
CREATE DATABASE IF NOT EXISTS fabricare
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE fabricare;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  full_name VARCHAR(255) NOT NULL,
  email VARCHAR(255) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  phone VARCHAR(50) NOT NULL DEFAULT '',
  location VARCHAR(255) NOT NULL DEFAULT '',
  created_at BIGINT NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'user',
  email_verified BOOLEAN NOT NULL DEFAULT TRUE,
  must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
  temp_password_expires_at BIGINT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS auth_tokens (
  token VARCHAR(64) PRIMARY KEY,
  user_id INT NOT NULL,
  created_at BIGINT NOT NULL,
  expires_at BIGINT NULL,
  CONSTRAINT fk_auth_user
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_auth_user_id (user_id)
) ENGINE=InnoDB;

-- Audit trail. Append-only: no foreign key on user_id, so deleting an account keeps its history.
CREATE TABLE IF NOT EXISTS activity_logs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  user_name VARCHAR(255) NOT NULL DEFAULT '',
  user_email VARCHAR(255) NOT NULL DEFAULT '',
  user_role VARCHAR(20) NOT NULL DEFAULT '',
  action VARCHAR(64) NOT NULL,
  module VARCHAR(64) NOT NULL,
  description VARCHAR(500) NOT NULL DEFAULT '',
  status VARCHAR(20) NOT NULL DEFAULT 'success',
  ip_address VARCHAR(64) NOT NULL DEFAULT '',
  created_at BIGINT NOT NULL,
  INDEX idx_activity_created (created_at),
  INDEX idx_activity_user (user_id)
) ENGINE=InnoDB;

-- The database refuses edits and deletions of log rows.
DROP TRIGGER IF EXISTS activity_logs_no_update;
CREATE TRIGGER activity_logs_no_update BEFORE UPDATE ON activity_logs FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Activity logs are read-only.';
DROP TRIGGER IF EXISTS activity_logs_no_delete;
CREATE TRIGGER activity_logs_no_delete BEFORE DELETE ON activity_logs FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Activity logs are read-only.';

-- In-app notifications, delivered live over /notifications/stream.
CREATE TABLE IF NOT EXISTS notifications (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  type VARCHAR(40) NOT NULL,
  title VARCHAR(160) NOT NULL,
  body VARCHAR(500) NOT NULL DEFAULT '',
  activity_log_id BIGINT NULL,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  created_at BIGINT NOT NULL,
  read_at BIGINT NULL,
  CONSTRAINT fk_notification_user
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_notification_user (user_id, id),
  INDEX idx_notification_unread (user_id, is_read)
) ENGINE=InnoDB;

-- One-time email codes for sign-up verification and password reset (stored as SHA-256 hashes).
CREATE TABLE IF NOT EXISTS email_codes (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  purpose VARCHAR(20) NOT NULL,
  code_hash VARCHAR(64) NOT NULL,
  attempts INT NOT NULL DEFAULT 0,
  created_at BIGINT NOT NULL,
  expires_at BIGINT NOT NULL,
  used_at BIGINT NULL,
  CONSTRAINT fk_email_code_user
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_email_code_user (user_id, purpose)
) ENGINE=InnoDB;
