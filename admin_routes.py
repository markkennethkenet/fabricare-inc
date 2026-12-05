"""Administrator-only routes: the activity log viewer."""
from flask import Blueprint, jsonify, request
from mysql.connector import Error as MySqlError

from database import PostgresUnavailable, get_connection

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

MAX_PAGE = 200
LOG_COLUMNS = ("id", "user_id", "user_name", "user_email", "user_role", "action", "module",
               "description", "status", "ip_address", "created_at")


@admin_bp.errorhandler(MySqlError)
@admin_bp.errorhandler(PostgresUnavailable)
def database_unavailable(_error):
    return jsonify({"error": "The activity log is temporarily unavailable. Please try again later."}), 503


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
