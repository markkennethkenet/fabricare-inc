import logging
import os
import re
import secrets
import time

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash
from mysql.connector import Error as MySqlError

import email_codes
import mailer
from activity_log import MODULE_ACCOUNT, MODULE_AUTH, STATUS_FAILED, log_activity
from database import PostgresUnavailable, get_connection, insert_user

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")
log = logging.getLogger(__name__)


@auth_bp.errorhandler(MySqlError)
@auth_bp.errorhandler(PostgresUnavailable)
def database_unavailable(_error):
    return jsonify({"error": "Account service is temporarily unavailable. Please try again later."}), 503


@auth_bp.errorhandler(mailer.EmailNotConfigured)
def email_not_configured(_error):
    return jsonify({"error": "Email isn't set up on the server yet. Please contact the administrator."}), 503


@auth_bp.errorhandler(mailer.EmailSendFailed)
def email_failed(_error):
    return jsonify({"error": "We couldn't send the email. Please try again in a moment."}), 502


USER_FIELDS = "id, full_name, email, phone, location, created_at, role, email_verified, must_change_password"
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Requests a user who must replace a temporary password may still make.
PASSWORD_CHANGE_ENDPOINTS = {"auth.me", "auth.change_password", "auth.logout"}


def _user_row_to_dict(row):
    def column(index, default):
        return row[index] if len(row) > index and row[index] is not None else default

    return {
        "id": row[0],
        "full_name": row[1],
        "email": row[2],
        "phone": row[3] or "",
        "location": row[4] or "",
        "created_at": row[5],
        "role": column(6, "user"),
        "email_verified": bool(column(7, True)),
        "must_change_password": bool(column(8, False)),
    }


def password_problem(password):
    """Why a new password is not acceptable, or None."""
    if not isinstance(password, str) or len(password) < 8:
        return "Use at least 8 characters for your password."
    if len(password) > 128:
        return "Use 128 characters or fewer for your password."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Use at least one letter and one number in your password."
    return None


def _valid_email(email):
    return len(email) <= 255 and bool(EMAIL_PATTERN.match(email))


def _fetch_user_by_id(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {USER_FIELDS}
            FROM users WHERE id = %s
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        cursor.close()
    if row is None:
        return None
    return _user_row_to_dict(row)


def _fetch_user_by_email(email):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT {USER_FIELDS}
            FROM users WHERE email = %s
            """,
            (email.lower().strip(),),
        )
        row = cursor.fetchone()
        cursor.close()
    if row is None:
        return None
    return _user_row_to_dict(row)


def _create_token(user_id, expires_at=None):
    token = secrets.token_urlsafe(32)
    now = int(time.time() * 1000)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO auth_tokens (token, user_id, created_at, expires_at)
            VALUES (%s, %s, %s, %s)
            """,
            (token, user_id, now, expires_at),
        )
        cursor.close()
    return token


def _delete_token(token):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM auth_tokens WHERE token = %s", (token,))
        cursor.close()


def _user_id_from_token(token):
    if not token:
        return None
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id FROM auth_tokens
            WHERE token = %s AND (expires_at IS NULL OR expires_at > %s)
            """,
            (token, int(time.time() * 1000)),
        )
        row = cursor.fetchone()
        cursor.close()
    if row is None:
        return None
    return row[0]


def _auth_user():
    """(user, token) for the request's bearer token, looked up once per request."""
    cached = g.get("_auth_user")
    if cached is not None:
        return cached
    g._auth_user = result = _lookup_auth_user()
    return result


def _lookup_auth_user():
    auth_header = request.headers.get("Authorization", "")
    token = None
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    user_id = _user_id_from_token(token)
    if user_id is None:
        return None, token
    user = _fetch_user_by_id(user_id)
    if user is None:
        if token:
            _delete_token(token)
        return None, token
    return user, token


def _require_auth():
    user, token = _auth_user()
    if user is None:
        return None, (jsonify({"error": "Unauthorized."}), 401)
    return user, None


@auth_bp.before_app_request
def require_password_change():
    """Until a temporary password is replaced, signed-in requests may only change it."""
    if not request.headers.get("Authorization", "").startswith("Bearer "):
        return None
    if request.endpoint in PASSWORD_CHANGE_ENDPOINTS or request.method == "OPTIONS":
        return None
    try:
        user, _ = _auth_user()
    except Exception:
        return None  # the route reports database problems itself
    if user and user.get("must_change_password"):
        return jsonify({"error": "Change your temporary password to continue.",
                        "password_change_required": True}), 403
    return None


def _revoke_tokens(user_id, keep=None):
    with get_connection() as conn:
        cursor = conn.cursor()
        if keep:
            cursor.execute("DELETE FROM auth_tokens WHERE user_id = %s AND token <> %s", (user_id, keep))
        else:
            cursor.execute("DELETE FROM auth_tokens WHERE user_id = %s", (user_id,))
        cursor.close()


def _send_code(user, purpose):
    """Issue a code and email it. Raises TooSoon, EmailNotConfigured or EmailSendFailed."""
    if not mailer.is_configured():
        raise mailer.EmailNotConfigured()
    code = email_codes.issue_code(user["id"], purpose)
    send = mailer.send_verification_code if purpose == email_codes.VERIFY else mailer.send_password_reset_code
    send(user["email"], user["full_name"], code, email_codes.CODE_MINUTES)


def _verification_needed(email, status=403, error=None):
    return jsonify({"error": error or "Verify your email to finish signing up. We sent a 6-digit code to "
                                      f"{email}.", "verification_required": True, "email": email}), status


@auth_bp.post("/demo")
def demo_sign_in():
    code = os.environ.get("FABRICARE_DEMO_CODE")
    user_id = os.environ.get("FABRICARE_DEMO_USER_ID", "")
    expiry = os.environ.get("FABRICARE_DEMO_EXPIRES_AT", "")
    if (
        request.remote_addr not in {"127.0.0.1", "::1"}
        or not code
        or not user_id.isdecimal()
        or (expiry != "never" and not expiry.isdecimal())
    ):
        return jsonify({"error": "Demo sign-in is unavailable."}), 404
    expires_at = None if expiry == "never" else int(expiry)
    if expires_at is not None and expires_at <= int(time.time() * 1000):
        return jsonify({"error": "This demo account has expired."}), 401
    data = request.get_json(silent=True)
    entered = data.get("code") if isinstance(data, dict) else None
    if not isinstance(entered, str) or not secrets.compare_digest(entered.strip().encode(), code.encode()):
        return jsonify({"error": "Incorrect demo code."}), 401
    user = _fetch_user_by_id(int(user_id))
    if user is None:
        return jsonify({"error": "Demo account is unavailable."}), 503
    log_activity(user, "login", MODULE_AUTH, "Signed in with the demo code.")
    return jsonify({"user": user, "token": _create_token(user["id"], expires_at), "expires_at": expires_at})


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").lower().strip()
    password = data.get("password") or ""

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, email, and password are required."}), 400
    if len(full_name) > 255:
        return jsonify({"error": "Use 255 characters or fewer for your name."}), 400
    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    problem = password_problem(password)
    if problem:
        return jsonify({"error": problem}), 400

    existing = _fetch_user_by_email(email)
    if existing and not existing["email_verified"]:
        return _verification_needed(email, 409, "This email is waiting for verification. Enter the code we "
                                                "sent, or ask for a new one.")
    if existing:
        return jsonify({"error": "An account with this email already exists."}), 409
    if not mailer.is_configured():
        raise mailer.EmailNotConfigured()

    with get_connection() as conn:
        user_id = insert_user(conn, full_name, email, generate_password_hash(password), int(time.time() * 1000),
                              email_verified=False)
    user = _fetch_user_by_id(user_id)
    log_activity(user, "register", MODULE_ACCOUNT, "Created an account with email and password; "
                                                  "waiting for email verification.")
    try:
        _send_code(user, email_codes.VERIFY)
    except (mailer.EmailSendFailed, email_codes.TooSoon):
        return jsonify({"verification_required": True, "email": email, "email_sent": False,
                        "message": "Your account was created, but we couldn't send the code. Tap Resend."}), 201
    log_activity(user, "send_verification", MODULE_ACCOUNT, "Sent the email verification code.")
    return jsonify({"verification_required": True, "email": email, "email_sent": True,
                    "message": f"We sent a 6-digit code to {email}."}), 201


@auth_bp.post("/verify-email")
def verify_email():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").lower().strip()
    user = _fetch_user_by_email(email) if email else None
    if user is None:
        return jsonify({"error": "This code is no longer valid. Ask for a new one."}), 400
    if user["email_verified"]:
        return jsonify({"error": "This email is already verified. Sign in instead."}), 409
    try:
        email_codes.consume_code(user["id"], email_codes.VERIFY, str(data.get("code") or ""))
    except email_codes.CodeError as error:
        log_activity(user, "verify_email", MODULE_ACCOUNT, str(error), STATUS_FAILED)
        return jsonify({"error": str(error)}), 400
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET email_verified = %s WHERE id = %s", (True, user["id"]))
        cursor.close()
    user = _fetch_user_by_id(user["id"])
    log_activity(user, "verify_email", MODULE_ACCOUNT, "Verified the email address.")
    token = _create_token(user["id"])
    log_activity(user, "login", MODULE_AUTH, "Signed in after verifying the email.")
    return jsonify({"token": token, "user": user})


@auth_bp.post("/resend-verification")
def resend_verification():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").lower().strip()
    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    user = _fetch_user_by_email(email)
    if user and not user["email_verified"]:
        try:
            _send_code(user, email_codes.VERIFY)
        except email_codes.TooSoon as wait:
            return jsonify({"error": str(wait), "retry_after": wait.seconds}), 429
        log_activity(user, "send_verification", MODULE_ACCOUNT, "Re-sent the email verification code.")
    # Same answer whether or not the account exists, so the form can't be used to look up emails.
    return jsonify({"message": f"If {email} is waiting for verification, a new code is on its way."})


@auth_bp.post("/forgot-password")
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").lower().strip()
    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    if not mailer.is_configured():
        raise mailer.EmailNotConfigured()
    user = _fetch_user_by_email(email)
    if user:
        try:
            _send_code(user, email_codes.RESET)
            log_activity(user, "forgot_password", MODULE_AUTH, "Sent a password reset code.")
        except email_codes.TooSoon:
            pass  # a code was sent moments ago; don't reveal that the account exists
        except mailer.EmailSendFailed:
            log_activity(user, "forgot_password", MODULE_AUTH, "The password reset email could not be sent.",
                         STATUS_FAILED)
            raise
    else:
        log_activity(None, "forgot_password", MODULE_AUTH, "Password reset asked for an unknown email.",
                     STATUS_FAILED, email=email)
    return jsonify({"message": f"If an account uses {email}, we sent it a 6-digit reset code. "
                               f"It expires in {email_codes.CODE_MINUTES} minutes."})


@auth_bp.post("/reset-password")
def reset_password():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").lower().strip()
    new_password = data.get("new_password") or ""
    problem = password_problem(new_password)
    if problem:
        return jsonify({"error": problem}), 400
    user = _fetch_user_by_email(email) if email else None
    if user is None:
        return jsonify({"error": "This code is no longer valid. Ask for a new one."}), 400
    try:
        email_codes.consume_code(user["id"], email_codes.RESET, str(data.get("code") or ""))
    except email_codes.CodeError as error:
        log_activity(user, "reset_password", MODULE_AUTH, str(error), STATUS_FAILED)
        return jsonify({"error": str(error)}), 400
    with get_connection() as conn:
        cursor = conn.cursor()
        # The code proves the user reads this inbox, so it also verifies the email, and any
        # temporary password from an administrator stops working.
        cursor.execute(
            "UPDATE users SET password_hash = %s, email_verified = %s, must_change_password = %s, "
            "temp_password_expires_at = NULL WHERE id = %s",
            (generate_password_hash(new_password), True, False, user["id"]))
        cursor.close()
    _revoke_tokens(user["id"])
    log_activity(user, "reset_password", MODULE_AUTH, "Reset the password with an email code; "
                                                      "signed out every device.")
    _notify_password_changed(user)
    return jsonify({"message": "Your password was reset. Sign in with your new password."})


def _notify_password_changed(user):
    try:
        if mailer.is_configured():
            mailer.send_password_changed(user["email"], user["full_name"])
    except (mailer.EmailNotConfigured, mailer.EmailSendFailed):
        pass  # the change itself succeeded; the in-app notification still reaches the user


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").lower().strip()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"SELECT {USER_FIELDS}, password_hash, temp_password_expires_at FROM users WHERE email = %s",
            (email,),
        )
        row = cursor.fetchone()
        cursor.close()

    if row is None:
        log_activity(None, "login", MODULE_AUTH, "Sign-in attempt for an unknown email.",
                     STATUS_FAILED, email=email)
        return jsonify({"error": "No account found with this email."}), 401

    user = _user_row_to_dict(row[:9])
    if not check_password_hash(row[9], password):
        log_activity(user, "login", MODULE_AUTH, "Sign-in failed: incorrect password.", STATUS_FAILED)
        return jsonify({"error": "Incorrect password."}), 401
    if not user["email_verified"]:
        log_activity(user, "login", MODULE_AUTH, "Sign-in blocked: email not verified.", STATUS_FAILED)
        return _verification_needed(email)
    if user["must_change_password"] and row[10] is not None and row[10] <= int(time.time() * 1000):
        log_activity(user, "login", MODULE_AUTH, "Sign-in blocked: temporary password expired.", STATUS_FAILED)
        return jsonify({"error": "Your temporary password has expired. Ask your administrator to send a new "
                                 "one, or use Forgot password."}), 401

    token = _create_token(user["id"])
    log_activity(user, "login", MODULE_AUTH, "Signed in with a temporary password; must change it."
                 if user["must_change_password"] else "Signed in with email and password.")
    return jsonify({"token": token, "user": user})


# FabriCare's public OAuth client IDs (web, Android). Phones send ID tokens issued to the web client.
DEFAULT_GOOGLE_CLIENT_IDS = (
    "1086302215166-3eoejdqn579frtqsukqtgndm9dbafl5l.apps.googleusercontent.com",
    "1086302215166-c74ai1kdmht8ma1m173933hun6q76p34.apps.googleusercontent.com",
)


def google_client_ids():
    """OAuth client IDs whose Google ID tokens this API accepts.

    GOOGLE_CLIENT_IDS (comma-separated) replaces the defaults; set it empty to turn Google sign-in off.
    """
    configured = os.environ.get("GOOGLE_CLIENT_IDS")
    if configured is None:
        return list(DEFAULT_GOOGLE_CLIENT_IDS)
    return [value.strip() for value in configured.split(",") if value.strip()]


def verify_google_token(token, audiences):
    """Check the ID token's signature, expiry, issuer and audience with Google's public keys."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, google_requests.Request(), audience=audiences,
                                        clock_skew_in_seconds=10)


@auth_bp.route("/google", methods=["POST"])
def google_sign_in():
    """Sign in with a Google ID token. A new email creates an account named after the Google profile;
    an existing email signs in to that account, so earlier scans stay with it."""
    data = request.get_json(silent=True) or {}
    token = data.get("id_token")
    if not isinstance(token, str) or not token.strip() or len(token) > 8192:
        return jsonify({"error": "Google did not return a sign-in token. Try again."}), 400
    audiences = google_client_ids()
    if not audiences:
        return jsonify({"error": "Google sign-in is not set up on the server yet."}), 503
    try:
        from google.auth.exceptions import GoogleAuthError, TransportError

        claims = verify_google_token(token.strip(), audiences)
    except TransportError:
        log.warning("Google sign-in keys could not be fetched")
        return jsonify({"error": "Could not reach Google to verify the sign-in. Try again."}), 503
    except (ValueError, GoogleAuthError):
        return jsonify({"error": "Google sign-in could not be verified. Try again."}), 401
    email = str(claims.get("email") or "").lower().strip()
    if not email or claims.get("email_verified") is not True:
        return jsonify({"error": "Use a Google account with a verified email address."}), 401
    name = (str(claims.get("name") or "").strip() or email.split("@")[0])[:255]

    user = _fetch_user_by_email(email)
    created = user is None
    if created:
        # Google accounts have no FabriCare password; store an unusable random hash.
        with get_connection() as conn:
            user_id = insert_user(conn, name, email, generate_password_hash(secrets.token_urlsafe(32)),
                                  int(time.time() * 1000))
        user = _fetch_user_by_id(user_id)
    if created:
        log_activity(user, "register", MODULE_ACCOUNT, "Created an account with Google sign-in.")
    log_activity(user, "login", MODULE_AUTH, "Signed in with Google.")
    picture = claims.get("picture")
    return jsonify({
        "token": _create_token(user["id"]), "user": user, "created": created,
        "picture": picture if isinstance(picture, str) and picture.startswith("https://") else None,
    }), 201 if created else 200


@auth_bp.route("/logout", methods=["POST"])
def logout():
    user, token = _auth_user()
    if token:
        _delete_token(token)
    if user:
        log_activity(user, "logout", MODULE_AUTH, "Signed out.")
    return jsonify({"message": "Logged out."})


@auth_bp.route("/me", methods=["GET"])
def me():
    user, error = _require_auth()
    if error:
        return error
    return jsonify({"user": user})


@auth_bp.route("/profile", methods=["PUT"])
def update_profile():
    user, error = _require_auth()
    if error:
        return error

    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").lower().strip()
    phone = (data.get("phone") or "").strip()
    location = (data.get("location") or "").strip()

    if not full_name or not email:
        return jsonify({"error": "Full name and email are required."}), 400

    if email != user["email"]:
        existing = _fetch_user_by_email(email)
        if existing and existing["id"] != user["id"]:
            return jsonify({"error": "This email is already used by another account."}), 409

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE users
            SET full_name = %s, email = %s, phone = %s, location = %s
            WHERE id = %s
            """,
            (full_name, email, phone, location, user["id"]),
        )
        cursor.close()

    updated = _fetch_user_by_id(user["id"])
    changed = [label for key, label in (("full_name", "name"), ("email", "email"), ("phone", "phone"),
                                        ("location", "location")) if (updated or {}).get(key) != user.get(key)]
    log_activity(updated or user, "update_profile", MODULE_ACCOUNT,
                 "Updated profile: " + (", ".join(changed) if changed else "no changes") + ".")
    return jsonify({"user": updated})


@auth_bp.route("/password", methods=["PUT"])
def change_password():
    user, error = _require_auth()
    if error:
        return error
    _, token = _auth_user()

    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""

    if not current_password or not new_password:
        return jsonify({"error": "Current and new password are required."}), 400
    problem = password_problem(new_password)
    if problem:
        return jsonify({"error": problem}), 400
    if new_password == current_password:
        return jsonify({"error": "Choose a new password that's different from the current one."}), 400

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT password_hash FROM users WHERE id = %s",
            (user["id"],),
        )
        row = cursor.fetchone()
        cursor.close()

    if row is None or not check_password_hash(row[0], current_password):
        log_activity(user, "change_password", MODULE_ACCOUNT, "Current password was incorrect.",
                     STATUS_FAILED)
        return jsonify({"error": "Current password is incorrect."}), 401

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET password_hash = %s, must_change_password = %s, temp_password_expires_at = NULL "
            "WHERE id = %s",
            (generate_password_hash(new_password), False, user["id"]),
        )
        cursor.close()

    _revoke_tokens(user["id"], keep=token)
    log_activity(user, "change_password", MODULE_ACCOUNT,
                 "Replaced the temporary password." if user.get("must_change_password")
                 else "Changed the account password; signed out other devices.")
    _notify_password_changed(user)
    return jsonify({"message": "Password updated.", "user": _fetch_user_by_id(user["id"])})
