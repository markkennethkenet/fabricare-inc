"""Audit trail: record who did what, in which module, and whether it worked.

Rows are append-only. Each row keeps a copy of the user's name, email and role at the time,
so the history stays readable after a profile change or account deletion.
"""
import logging
import time

from flask import request

from database import get_connection, insert_returning_id

log = logging.getLogger(__name__)

ROLES = ("user", "admin")

# Module names shown in the admin filter.
MODULE_AUTH = "Authentication"
MODULE_ACCOUNT = "Account"
MODULE_ADMIN = "Administration"
MODULE_SCAN = "Scanning"

STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"


def _client_ip():
    try:
        forwarded = request.headers.get("X-Forwarded-For", "")
        return (forwarded.split(",")[0].strip() or request.remote_addr or "")[:64]
    except RuntimeError:  # outside a request
        return ""


def log_activity(user, action, module, description="", status=STATUS_SUCCESS, *, email=None):
    """Record one activity and return its id (None if it could not be stored). Never raises:
    a logging failure must not break the user's request.

    user is the account dict (or None for anonymous attempts, such as a login with an unknown
    email); email names the account an anonymous attempt was for.
    """
    user = user or {}
    row = (
        user.get("id"),
        str(user.get("full_name") or "")[:255],
        str(user.get("email") or email or "")[:255],
        str(user.get("role") or ("" if not user else "user"))[:20],
        action[:64],
        module[:64],
        str(description or "")[:500],
        status[:20],
        _client_ip(),
        int(time.time() * 1000),
    )
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            activity_id = insert_returning_id(
                cursor,
                """
                INSERT INTO activity_logs (user_id, user_name, user_email, user_role, action, module,
                                           description, status, ip_address, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                row,
            )
            cursor.close()
    except Exception:
        log.warning("Could not record activity %s in %s", action, module)
        return None
    # Activities that matter to someone also reach them as a live notification.
    from notifications import notify_for_activity
    notify_for_activity(activity_id, user or None, action, status, email=email)
    return activity_id
