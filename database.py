import logging
import threading
import time
import tempfile
from contextlib import contextmanager
from functools import lru_cache

import mysql.connector
from mysql.connector import Error as MySqlError

from db_config import DbConfig


class PostgresUnavailable(RuntimeError):
    """The PostgreSQL driver reported a database error."""


@lru_cache(maxsize=1)
def _ca_file(pem):
    # Aiven's CA is public, but keep deployment configuration out of source.
    with tempfile.NamedTemporaryFile(mode="w", suffix=".pem", delete=False,
                                     encoding="ascii") as certificate:
        certificate.write(pem)
        return certificate.name


def _connect(use_database=True):
    if DbConfig.postgres_dsn:
        return _connect_postgres()
    kwargs = {
        "host": DbConfig.host,
        "port": DbConfig.port,
        "user": DbConfig.user,
        "password": DbConfig.password,
        "connection_timeout": 5,
    }
    if use_database:
        kwargs["database"] = DbConfig.database
    ca = _ca_file(DbConfig.ssl_ca_pem) if DbConfig.ssl_ca_pem else DbConfig.ssl_ca
    if ca:
        kwargs.update(ssl_ca=ca, ssl_verify_cert=True, ssl_verify_identity=True,
                      ssl_disabled=False)
    elif DbConfig.host.endswith(".aivencloud.com"):
        raise ValueError("Configure MYSQL_SSL_CA_PEM or MYSQL_SSL_CA for Aiven TLS verification.")
    return mysql.connector.connect(**kwargs)


def _connect_postgres():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    params = conninfo_to_dict(DbConfig.postgres_dsn)
    ca = (_ca_file(DbConfig.postgres_ssl_ca_pem) if DbConfig.postgres_ssl_ca_pem
          else DbConfig.postgres_ssl_ca)
    if ca:
        params.update(sslrootcert=ca, sslmode="verify-full")
    elif params.get("host") not in {"localhost", "127.0.0.1", "::1"}:
        raise PostgresUnavailable("Configure the PostgreSQL CA for the remote database.")
    params["connect_timeout"] = 5
    return psycopg.connect(**params)


# A hosted database can be asleep when the API starts. init_schema() then fails, so the first
# connection after the database returns finishes the table setup before any account query runs.
SCHEMA_RETRY_SECONDS = 5
_schema_lock = threading.RLock()
_schema_pending = False
_schema_running = False
_schema_retry_at = 0.0


def defer_schema():
    """Call after a failed startup init_schema() to have get_connection() retry it."""
    global _schema_pending
    _schema_pending = True


def _finish_pending_schema():
    global _schema_pending, _schema_running, _schema_retry_at
    with _schema_lock:  # other requests wait here instead of querying half-built tables
        if not _schema_pending or _schema_running or time.monotonic() < _schema_retry_at:
            return  # done, called from init_schema() itself, or tried moments ago
        _schema_running = True
        try:
            init_schema()
            _schema_pending = False
            logging.info("Database schema is ready after a delayed start.")
        except Exception:
            _schema_retry_at = time.monotonic() + SCHEMA_RETRY_SECONDS
            raise
        finally:
            _schema_running = False


@contextmanager
def get_connection(use_database=True):
    if _schema_pending:
        _finish_pending_schema()
    if DbConfig.postgres_dsn:
        import psycopg

        try:
            with _connect_postgres() as conn:
                yield conn
        except psycopg.Error:
            raise PostgresUnavailable("PostgreSQL operation failed.") from None
        return

    conn = _connect(use_database=use_database)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_database_exists():
    with get_connection(use_database=False) as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{DbConfig.database}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        cursor.close()


# Columns added to users after the first release. Accounts that existed before email verification
# count as verified; new sign-ups are inserted with email_verified false.
USER_COLUMNS = (
    ("role", "VARCHAR(20) NOT NULL DEFAULT 'user'"),
    ("email_verified", "BOOLEAN NOT NULL DEFAULT TRUE"),
    ("must_change_password", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("temp_password_expires_at", "BIGINT NULL"),
)


def init_schema():
    if DbConfig.postgres_dsn:
        with get_connection() as conn:
            init_postgres_schema(conn)
        return
    ensure_database_exists()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                full_name VARCHAR(255) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                phone VARCHAR(50) NOT NULL DEFAULT '',
                location VARCHAR(255) NOT NULL DEFAULT '',
                created_at BIGINT NOT NULL
            ) ENGINE=InnoDB
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_tokens (
                token VARCHAR(64) PRIMARY KEY,
                user_id INT NOT NULL,
                created_at BIGINT NOT NULL,
                expires_at BIGINT NULL,
                CONSTRAINT fk_auth_user
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                INDEX idx_auth_user_id (user_id)
            ) ENGINE=InnoDB
            """
        )
        for column, definition in USER_COLUMNS:
            cursor.execute(
                """
                SELECT COUNT(*) FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = %s
                """,
                (column,),
            )
            if cursor.fetchone()[0] == 0:
                cursor.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        cursor.execute(
            """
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
            ) ENGINE=InnoDB
            """
        )
        _protect_mysql_activity_logs(cursor)
        cursor.execute(
            """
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
            ) ENGINE=InnoDB
            """
        )
        cursor.execute(
            """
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
            ) ENGINE=InnoDB
            """
        )
        cursor.close()


# The audit trail is append-only: the API never updates or deletes rows, and these triggers make
# the database refuse it too. Users are not foreign keys, so deleting an account keeps its history.
def _protect_mysql_activity_logs(cursor):
    for event in ("UPDATE", "DELETE"):
        name = f"activity_logs_no_{event.lower()}"
        try:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.TRIGGERS "
                "WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME = %s", (name,))
            if cursor.fetchone()[0]:
                continue
            cursor.execute(
                f"CREATE TRIGGER {name} BEFORE {event} ON activity_logs FOR EACH ROW "
                "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Activity logs are read-only.'")
        except MySqlError:
            # Hosted MySQL can refuse triggers without extra privileges; the API stays append-only.
            logging.warning("Could not create the read-only trigger on activity_logs.")


def init_postgres_schema(conn):
    with conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                full_name VARCHAR(255) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                phone VARCHAR(50) NOT NULL DEFAULT '',
                location VARCHAR(255) NOT NULL DEFAULT '',
                created_at BIGINT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS auth_tokens (
                token VARCHAR(64) PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at BIGINT NOT NULL,
                expires_at BIGINT
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_user_id ON auth_tokens(user_id)")
        for column, definition in USER_COLUMNS:
            cursor.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column} {definition}")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_codes (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                purpose VARCHAR(20) NOT NULL,
                code_hash VARCHAR(64) NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at BIGINT NOT NULL,
                expires_at BIGINT NOT NULL,
                used_at BIGINT
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_code_user ON email_codes(user_id, purpose)")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS activity_logs (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                user_id INTEGER,
                user_name VARCHAR(255) NOT NULL DEFAULT '',
                user_email VARCHAR(255) NOT NULL DEFAULT '',
                user_role VARCHAR(20) NOT NULL DEFAULT '',
                action VARCHAR(64) NOT NULL,
                module VARCHAR(64) NOT NULL,
                description VARCHAR(500) NOT NULL DEFAULT '',
                status VARCHAR(20) NOT NULL DEFAULT 'success',
                ip_address VARCHAR(64) NOT NULL DEFAULT '',
                created_at BIGINT NOT NULL
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_logs(created_at)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_user ON activity_logs(user_id)")
        cursor.execute("""
            CREATE OR REPLACE FUNCTION activity_logs_read_only() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'Activity logs are read-only.';
            END;
            $$ LANGUAGE plpgsql
        """)
        cursor.execute("DROP TRIGGER IF EXISTS activity_logs_read_only ON activity_logs")
        cursor.execute("""
            CREATE TRIGGER activity_logs_read_only BEFORE UPDATE OR DELETE ON activity_logs
            FOR EACH ROW EXECUTE FUNCTION activity_logs_read_only()
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                type VARCHAR(40) NOT NULL,
                title VARCHAR(160) NOT NULL,
                body VARCHAR(500) NOT NULL DEFAULT '',
                activity_log_id BIGINT,
                is_read BOOLEAN NOT NULL DEFAULT FALSE,
                created_at BIGINT NOT NULL,
                read_at BIGINT
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_user ON notifications(user_id, id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_notification_unread ON notifications(user_id, is_read)")


def insert_user(conn, full_name, email, password_hash, created_at, *, role="user", email_verified=True,
                must_change_password=False, temp_password_expires_at=None):
    sql = """
        INSERT INTO users (full_name, email, password_hash, phone, location, created_at, role,
                           email_verified, must_change_password, temp_password_expires_at)
        VALUES (%s, %s, %s, '', '', %s, %s, %s, %s, %s)
    """
    params = (full_name, email, password_hash, created_at, role, email_verified, must_change_password,
              temp_password_expires_at)
    with conn.cursor() as cursor:
        return insert_returning_id(cursor, sql, params)


def insert_returning_id(cursor, sql, params):
    """Run an INSERT and return the new row's id on MySQL or PostgreSQL."""
    if DbConfig.postgres_dsn:
        cursor.execute(sql + " RETURNING id", params)
        return cursor.fetchone()[0]
    cursor.execute(sql, params)
    return cursor.lastrowid


def ping_database():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
    return True


def db_error_message(exc):
    if isinstance(exc, MySqlError):
        return str(exc)
    return str(exc)
