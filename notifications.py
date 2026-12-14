"""In-app notifications: stored per user, delivered live over Server-Sent Events.

Activities recorded in the audit trail (activity_log.log_activity) call notify_for_activity, which
decides who should hear about them. A scheduled job (Vercel Cron, or the in-process scheduler on a
long-running host) sends time-based care reminders.

The live stream (GET /notifications/stream) checks the database every couple of seconds, so a
notification created by any API instance reaches the user without a page refresh. Browsers cannot
send an Authorization header with EventSource, so the app first trades its session for a
one-minute signed stream ticket.
"""
import hmac
import json
import logging
import os
import secrets
import threading
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from mysql.connector import Error as MySqlError

from database import PostgresUnavailable, get_connection, insert_returning_id

log = logging.getLogger(__name__)
notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")

COLUMNS = ("id", "type", "title", "body", "activity_log_id", "is_read", "created_at", "read_at")
STREAM_SECONDS = 25        # each stream ends after this; EventSource reconnects on its own
POLL_SECONDS = 2
TICKET_SECONDS = 60
FAILED_SIGN_IN_ALERT = 3   # failed sign-ins on one account within the window alert the admins
FAILED_SIGN_IN_WINDOW_MS = 15 * 60 * 1000
REMINDER_IDLE_MS = 7 * 24 * 60 * 60 * 1000

_fallback_secret = secrets.token_urlsafe(32)


def _now():
    return int(time.time() * 1000)


@notifications_bp.errorhandler(MySqlError)
@notifications_bp.errorhandler(PostgresUnavailable)
def database_unavailable(_error):
    return jsonify({"error": "Notifications are temporarily unavailable. Please try again later."}), 503


# ---------------------------------------------------------------- creating notifications

def create_notification(user_id, kind, title, body="", activity_log_id=None):
    """Store one notification. Returns its id, or None if it could not be stored. Never raises."""
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            new_id = insert_returning_id(
                cursor,
                """
                INSERT INTO notifications (user_id, type, title, body, activity_log_id, is_read, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, kind[:40], title[:160], (body or "")[:500], activity_log_id, False, _now()),
            )
            cursor.close()
        return new_id
    except Exception:
        log.warning("Could not store a %s notification", kind)
        return None


def admin_ids(exclude=None):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE role = %s", ("admin",))
        ids = [row[0] for row in cursor.fetchall()]
        cursor.close()
    return [user_id for user_id in ids if user_id != exclude]


def notify_admins(kind, title, body="", activity_log_id=None, exclude=None):
    try:
        recipients = admin_ids(exclude)
    except Exception:
        log.warning("Could not look up administrators for a %s notification", kind)
        return
    for user_id in recipients:
        create_notification(user_id, kind, title, body, activity_log_id)


def _recent_failed_sign_ins(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM activity_logs WHERE user_id = %s AND action = %s AND status = %s "
            "AND created_at >= %s",
            (user_id, "login", "failed", _now() - FAILED_SIGN_IN_WINDOW_MS),
        )
        count = cursor.fetchone()[0]
        cursor.close()
    return count


def notify_for_activity(activity_log_id, user, action, status, *, email=None):
    """Turn an audit-trail entry into notifications for the people it concerns. Never raises."""
    try:
        _notify_for_activity(activity_log_id, user, action, status)
    except Exception:
        log.warning("Could not create notifications for activity %s", action)


def _notify_for_activity(activity_log_id, user, action, status):
    if not user or not user.get("id"):
        return  # anonymous attempts (unknown email) have nobody to notify
    user_id = user["id"]
    name = user.get("full_name") or user.get("email") or "A user"
    ok = status == "success"

    def to_user(kind, title, body):
        create_notification(user_id, kind, title, body, activity_log_id)

    welcome = ("welcome", "Welcome to FabriCare",
               "Scan a garment to identify its fabric, check for damage and get care advice.")
    if action == "register" and ok:
        if user.get("email_verified", True):  # email sign-ups are welcomed once verified
            to_user(*welcome)
        notify_admins("new_user", "New user registered", f"{name} ({user.get('email', '')}) created an account.",
                      activity_log_id, exclude=user_id)
    elif action == "login" and ok:
        to_user("security", "New sign-in to your account",
                "If this wasn't you, change your password right away.")
    elif action == "login":
        to_user("security", "Failed sign-in attempt",
                "Someone entered a wrong password for your account.")
        if _recent_failed_sign_ins(user_id) == FAILED_SIGN_IN_ALERT:
            notify_admins("security_alert", "Repeated failed sign-ins",
                          f"{FAILED_SIGN_IN_ALERT} failed sign-ins for {user.get('email', name)} in 15 minutes.",
                          activity_log_id)
    elif action == "verify_email" and ok:
        to_user(*welcome)
    elif action == "reset_password" and ok:
        to_user("security", "Your password was reset",
                "You reset your password with an email code, and every device was signed out.")
    elif action == "change_password" and ok:
        to_user("security", "Your password was changed",
                "If you didn't change it, contact the FabriCare administrator.")
    elif action == "update_profile" and ok:
        to_user("account", "Profile updated", "Your FabriCare profile details were saved.")
    elif action == "change_role" and ok:
        role = user.get("role", "user")
        to_user("account", "Your account role changed",
                "You are now an administrator." if role == "admin" else "You are now a regular user.")


# ---------------------------------------------------------------- scheduled reminders

def send_care_reminders():
    """Remind users who have not signed in for a week, at most once a week. Returns how many."""
    now = _now()
    cutoff = now - REMINDER_IDLE_MS
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT u.id FROM users u
            WHERE NOT EXISTS (SELECT 1 FROM activity_logs a WHERE a.user_id = u.id AND a.action = %s
                                AND a.status = %s AND a.created_at >= %s)
              AND NOT EXISTS (SELECT 1 FROM notifications n WHERE n.user_id = u.id AND n.type = %s
                                AND n.created_at >= %s)
            """,
            ("login", "success", cutoff, "care_reminder", cutoff),
        )
        recipients = [row[0] for row in cursor.fetchall()]
        cursor.close()
    for user_id in recipients:
        create_notification(user_id, "care_reminder", "Time for a garment check",
                            "It's been a week. Scan a favourite garment to catch wear early and keep its care on track.")
    from activity_log import MODULE_ADMIN, log_activity
    log_activity({"id": None, "full_name": "Scheduler", "role": "system"}, "send_care_reminders",
                 MODULE_ADMIN, f"Sent {len(recipients)} weekly care reminder(s).")
    return len(recipients)


def start_scheduler(interval_seconds=24 * 60 * 60):
    """Run send_care_reminders on a long-running host (FABRICARE_SCHEDULER=1). Vercel uses Cron instead."""
    def loop():
        while True:
            time.sleep(interval_seconds)
            try:
                send_care_reminders()
            except Exception:
                log.warning("Scheduled care reminders failed")

    thread = threading.Thread(target=loop, name="care-reminders", daemon=True)
    thread.start()
    return thread


@notifications_bp.route("/cron/care-reminders", methods=["GET", "POST"])
def cron_care_reminders():
    """Called by Vercel Cron, which sends Authorization: Bearer $CRON_SECRET."""
    secret = os.environ.get("CRON_SECRET", "")
    supplied = request.headers.get("Authorization", "")
    if not secret or not hmac.compare_digest(supplied.encode(), f"Bearer {secret}".encode()):
        return jsonify({"error": "Not found."}), 404
    return jsonify({"sent": send_care_reminders()})


# ---------------------------------------------------------------- reading notifications

def _current_user():
    from auth_routes import _auth_user

    user, _ = _auth_user()
    if user is None:
        return None, (jsonify({"error": "Unauthorized."}), 401)
    return user, None


def _row(row):
    item = dict(zip(COLUMNS, row))
    item["is_read"] = bool(item["is_read"])
    return item


def _unread_count(cursor, user_id):
    cursor.execute("SELECT COUNT(*) FROM notifications WHERE user_id = %s AND is_read = %s", (user_id, False))
    return cursor.fetchone()[0]


@notifications_bp.get("")
def list_notifications():
    """Newest first. Query: limit (1-100, default 30), before (id, for paging), unread=1."""
    user, error = _current_user()
    if error:
        return error
    try:
        limit = min(max(int(request.args.get("limit", 30)), 1), 100)
        before = int(request.args["before"]) if request.args.get("before") else None
    except ValueError:
        return jsonify({"error": "limit and before must be whole numbers."}), 400
    where, params = "user_id = %s", [user["id"]]
    if before is not None:
        where += " AND id < %s"
        params.append(before)
    if request.args.get("unread") == "1":
        where += " AND is_read = %s"
        params.append(False)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT {', '.join(COLUMNS)} FROM notifications WHERE {where} "
                       "ORDER BY id DESC LIMIT %s", tuple(params) + (limit + 1,))
        rows = cursor.fetchall()
        unread = _unread_count(cursor, user["id"])
        cursor.close()
    return jsonify({"notifications": [_row(r) for r in rows[:limit]], "unread_count": unread,
                    "has_more": len(rows) > limit})


@notifications_bp.get("/unread-count")
def unread_count():
    user, error = _current_user()
    if error:
        return error
    with get_connection() as conn:
        cursor = conn.cursor()
        count = _unread_count(cursor, user["id"])
        cursor.close()
    return jsonify({"unread_count": count})


@notifications_bp.route("/<int:notification_id>", methods=["PATCH"])
def mark_one(notification_id):
    """Body: {"read": true|false}. Only the owner's notifications can change."""
    user, error = _current_user()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("read"), bool):
        return jsonify({"error": "Send read as true or false."}), 400
    read = data["read"]
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE notifications SET is_read = %s, read_at = %s WHERE id = %s AND user_id = %s",
                       (read, _now() if read else None, notification_id, user["id"]))
        changed = cursor.rowcount
        unread = _unread_count(cursor, user["id"])
        cursor.close()
    if not changed:
        return jsonify({"error": "Notification not found."}), 404
    return jsonify({"id": notification_id, "is_read": read, "unread_count": unread})


@notifications_bp.post("/read-all")
def mark_all_read():
    user, error = _current_user()
    if error:
        return error
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE notifications SET is_read = %s, read_at = %s WHERE user_id = %s AND is_read = %s",
                       (True, _now(), user["id"], False))
        cursor.close()
    return jsonify({"unread_count": 0})


# ---------------------------------------------------------------- live stream

def _serializer():
    secret = os.environ.get("FABRICARE_SECRET_KEY") or _fallback_secret
    return URLSafeTimedSerializer(secret, salt="notification-stream")


@notifications_bp.post("/stream-ticket")
def stream_ticket():
    user, error = _current_user()
    if error:
        return error
    return jsonify({"ticket": _serializer().dumps({"uid": user["id"]}), "expires_in": TICKET_SECONDS})


def user_id_from_ticket(ticket):
    if not ticket:
        return None
    try:
        data = _serializer().loads(ticket, max_age=TICKET_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    user_id = data.get("uid") if isinstance(data, dict) else None
    return user_id if isinstance(user_id, int) else None


def _event(name, data, event_id=None):
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _poll(user_id, after_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT {', '.join(COLUMNS)} FROM notifications WHERE user_id = %s AND id > %s "
                       "ORDER BY id LIMIT 50", (user_id, after_id))
        rows = cursor.fetchall()
        unread = _unread_count(cursor, user_id)
        cursor.close()
    return [_row(r) for r in rows], unread


def _latest_id(user_id):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COALESCE(MAX(id), 0) FROM notifications WHERE user_id = %s", (user_id,))
        latest = cursor.fetchone()[0]
        cursor.close()
    return latest


@notifications_bp.get("/stream")
def stream():
    """Server-Sent Events: `unread` (count) whenever it changes and `notification` for each new one.
    Resumes after Last-Event-ID (sent by EventSource on reconnect) or ?after=<id>."""
    user_id = user_id_from_ticket(request.args.get("ticket"))
    if user_id is None:
        return jsonify({"error": "Stream ticket is missing or expired."}), 401
    resume = request.headers.get("Last-Event-ID") or request.args.get("after") or ""
    after_id = int(resume) if resume.isdecimal() else _latest_id(user_id)

    def events(after_id):
        yield f"retry: 3000\n\n"
        deadline = time.monotonic() + STREAM_SECONDS
        last_unread = None
        last_sent = time.monotonic()
        while True:
            try:
                rows, unread = _poll(user_id, after_id)
            except Exception:
                log.warning("Notification stream poll failed")
                return  # the client reconnects
            sent = False
            for row in rows:
                after_id = row["id"]
                yield _event("notification", row, row["id"])
                sent = True
            if unread != last_unread:
                last_unread = unread
                yield _event("unread", {"unread_count": unread}, after_id)
                sent = True
            if sent:
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= 10:
                yield ": keep-alive\n\n"  # stops proxies closing an idle connection
                last_sent = time.monotonic()
            if time.monotonic() >= deadline:
                return
            time.sleep(POLL_SECONDS)

    return Response(stream_with_context(events(after_id)), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
