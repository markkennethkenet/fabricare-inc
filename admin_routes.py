"""Administrator-only routes: the activity log viewer and user accounts."""
import secrets
import string
import time

from flask import Blueprint, jsonify, request
from mysql.connector import Error as MySqlError
from werkzeug.security import generate_password_hash

import mailer
from activity_log import MODULE_ADMIN, ROLES, STATUS_FAILED, log_activity
from database import PostgresUnavailable, get_connection, insert_user

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

MAX_PAGE = 200
LOG_COLUMNS = ("id", "user_id", "user_name", "user_email", "user_role", "action", "module",
               "description", "status", "ip_address", "created_at")


@admin_bp.errorhandler(MySqlError)
@admin_bp.errorhandler(PostgresUnavailable)
def database_unavailable(_error):
    return jsonify({"error": "The activity log is temporarily unavailable. Please try again later."}), 503


@admin_bp.errorhandler(mailer.EmailNotConfigured)
def email_not_configured(_error):
    return jsonify({"error": "Email isn't set up on the server yet, so credentials can't be sent."}), 503


@admin_bp.errorhandler(mailer.EmailSendFailed)
def email_failed(_error):
    return jsonify({"error": "We couldn't send the credentials email. Please try again."}), 502


def require_admin():
    """Return (user, None) for a signed-in administrator, else (None, error response)."""
    from auth_routes import _auth_user

    user, _ = _auth_user()
    if user is None:
        return None, (jsonify({"error": "Unauthorized."}), 401)
    if user.get("role") != "admin":
        return None, (jsonify({"error": "Administrator access is required."}), 403)
    return user, None


def _int_arg(name, default=None, minimum=None, maximum=None):
    raw = request.args.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number.") from None
    if minimum is not None and value < minimum:
        value = minimum
    if maximum is not None and value > maximum:
        value = maximum
    return value


def _filters():
    """Build the WHERE clause from the query string. Values are always bound parameters."""
    clauses, params = [], []
    search = request.args.get("q", "").strip()[:100]
    if search:
        like = f"%{search.lower()}%"
        clauses.append("(LOWER(user_name) LIKE %s OR LOWER(user_email) LIKE %s "
                       "OR LOWER(action) LIKE %s OR LOWER(description) LIKE %s)")
        params += [like] * 4
    for column in ("action", "module", "status"):
        value = request.args.get(column, "").strip()
        if value:
            clauses.append(f"{column} = %s")
            params.append(value[:64])
    role = request.args.get("role", "").strip()
    if role:
        clauses.append("user_role = %s")
        params.append(role[:20])
    user_id = _int_arg("user_id")
    if user_id is not None:
        clauses.append("user_id = %s")
        params.append(user_id)
    since = _int_arg("from", minimum=0)
    if since is not None:
        clauses.append("created_at >= %s")
        params.append(since)
    until = _int_arg("to", minimum=0)
    if until is not None:
        clauses.append("created_at <= %s")
        params.append(until)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


@admin_bp.get("/activity-logs")
def activity_logs():
    """Newest first. Filters: q, action, module, status, role, user_id, from, to (epoch ms).
    Paging: limit (1-200, default 50) and offset."""
    _, error = require_admin()
    if error:
        return error
    try:
        where, params = _filters()
        limit = _int_arg("limit", 50, 1, MAX_PAGE)
        offset = _int_arg("offset", 0, 0)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM activity_logs{where}", tuple(params))
        total = cursor.fetchone()[0]
        cursor.execute(
            f"SELECT {', '.join(LOG_COLUMNS)} FROM activity_logs{where} "
            "ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
            tuple(params) + (limit, offset),
        )
        rows = cursor.fetchall()
        cursor.execute("SELECT DISTINCT action FROM activity_logs ORDER BY action")
        actions = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT DISTINCT module FROM activity_logs ORDER BY module")
        modules = [row[0] for row in cursor.fetchall()]
        cursor.close()

    return jsonify({
        "logs": [dict(zip(LOG_COLUMNS, row)) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "actions": actions,
        "modules": modules,
    })


# ---------------------------------------------------------------- user accounts

TEMP_PASSWORD_HOURS = 72
USER_COLUMNS = ("id", "full_name", "email", "role", "email_verified", "must_change_password",
                "temp_password_expires_at", "created_at")
# No look-alike characters (0/O, 1/l/I), so the password is easy to type from an email.
_TEMP_ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")


def generate_temporary_password(length=12):
    """A random password with at least one lower-case letter, upper-case letter and digit."""
    while True:
        password = "".join(secrets.choice(_TEMP_ALPHABET) for _ in range(length))
        if (any(c.islower() for c in password) and any(c.isupper() for c in password)
                and any(c.isdigit() for c in password)):
            return password


def _user_json(row):
    item = dict(zip(USER_COLUMNS, row))
    item["email_verified"] = bool(item["email_verified"])
    item["must_change_password"] = bool(item["must_change_password"])
    return item


def _fetch_account(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT {', '.join(USER_COLUMNS)} FROM users WHERE id = %s", (user_id,))
        row = cursor.fetchone()
        cursor.close()
    return _user_json(row) if row else None


@admin_bp.get("/users")
def list_users():
    """Newest first. Query: q (name or email), limit (1-200, default 100), offset."""
    _, error = require_admin()
    if error:
        return error
    try:
        limit = _int_arg("limit", 100, 1, MAX_PAGE)
        offset = _int_arg("offset", 0, 0)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    where, params = "", []
    search = request.args.get("q", "").strip()[:100]
    if search:
        where = " WHERE LOWER(full_name) LIKE %s OR LOWER(email) LIKE %s"
        params = [f"%{search.lower()}%"] * 2
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM users{where}", tuple(params))
        total = cursor.fetchone()[0]
        cursor.execute(f"SELECT {', '.join(USER_COLUMNS)} FROM users{where} ORDER BY created_at DESC, id DESC "
                       "LIMIT %s OFFSET %s", tuple(params) + (limit, offset))
        rows = cursor.fetchall()
        cursor.close()
    return jsonify({"users": [_user_json(r) for r in rows], "total": total})


def _email_temporary_password(admin, account, temporary_password):
    mailer.send_temporary_credentials(account["email"], account["full_name"], temporary_password,
                                      TEMP_PASSWORD_HOURS, admin.get("full_name"))


@admin_bp.post("/users")
def create_user():
    """Body: {full_name, email, role}. Emails a temporary password the user must change at first sign-in."""
    admin, error = require_admin()
    if error:
        return error
    from auth_routes import _fetch_user_by_email, _valid_email

    data = request.get_json(silent=True) or {}
    full_name = str(data.get("full_name") or "").strip()
    email = str(data.get("email") or "").lower().strip()
    role = str(data.get("role") or "user")
    if not full_name or len(full_name) > 255:
        return jsonify({"error": "Enter the person's full name."}), 400
    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    if role not in ROLES:
        return jsonify({"error": "Choose a valid role."}), 400
    if _fetch_user_by_email(email):
        return jsonify({"error": "An account with this email already exists."}), 409
    if not mailer.is_configured():
        raise mailer.EmailNotConfigured()

    temporary_password = generate_temporary_password()
    now = int(time.time() * 1000)
    with get_connection() as conn:
        user_id = insert_user(conn, full_name, email, generate_password_hash(temporary_password), now, role=role,
                              email_verified=True, must_change_password=True,
                              temp_password_expires_at=now + TEMP_PASSWORD_HOURS * 3600 * 1000)
    account = _fetch_account(user_id)
    try:
        _email_temporary_password(admin, account, temporary_password)
    except (mailer.EmailNotConfigured, mailer.EmailSendFailed):
        # Without the email nobody can sign in to the account, so don't leave it behind.
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
            cursor.close()
        log_activity(admin, "create_user", MODULE_ADMIN,
                     f"Could not email credentials to {email}; the account was not created.", STATUS_FAILED)
        raise
    log_activity(admin, "create_user", MODULE_ADMIN,
                 f"Created {role} account {email} (ID {user_id}) and emailed a temporary password.")
    from notifications import create_notification
    create_notification(user_id, "account", "Welcome to FabriCare",
                        f"{admin.get('full_name') or 'An administrator'} created your account. Set your own "
                        "password to get started.")
    return jsonify({"user": account, "message": f"Account created. We emailed a temporary password to {email}."}), 201


@admin_bp.post("/users/<int:user_id>/resend-credentials")
def resend_credentials(user_id):
    """Issue a fresh temporary password to an account that hasn't set its own yet."""
    admin, error = require_admin()
    if error:
        return error
    account = _fetch_account(user_id)
    if account is None:
        return jsonify({"error": "Account not found."}), 404
    if not account["must_change_password"]:
        return jsonify({"error": "This person already set their own password. They can use Forgot password."}), 409
    if not mailer.is_configured():
        raise mailer.EmailNotConfigured()
    temporary_password = generate_temporary_password()
    expires = int(time.time() * 1000) + TEMP_PASSWORD_HOURS * 3600 * 1000
    _email_temporary_password(admin, account, temporary_password)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password_hash = %s, temp_password_expires_at = %s WHERE id = %s",
                       (generate_password_hash(temporary_password), expires, user_id))
        cursor.execute("DELETE FROM auth_tokens WHERE user_id = %s", (user_id,))
        cursor.close()
    log_activity(admin, "resend_credentials", MODULE_ADMIN,
                 f"Emailed a new temporary password to {account['email']} (ID {user_id}).")
    return jsonify({"user": _fetch_account(user_id),
                    "message": f"We emailed a new temporary password to {account['email']}."})
