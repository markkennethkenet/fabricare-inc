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
  role VARCHAR(20) NOT NULL DEFAULT 'user'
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
