"""Audit-trail entries for garment scans: analyses, damage reviews and deletions.

Scan results stay on the user's device, so the app reports a deletion after it happens. Only
signed-in users are recorded. The account comes from the password-change check that already ran for
the request, so a scan made while the database is down doesn't wait for a second failed lookup.
"""
import logging

from flask import Blueprint, g, jsonify, request

from activity_log import MODULE_SCAN, STATUS_FAILED, STATUS_SUCCESS, log_activity

log = logging.getLogger(__name__)
scan_activity_bp = Blueprint("scan_activity", __name__, url_prefix="/scans")

ANALYZE_PATHS = {"/analyze", "/predict/hybrid"}
REVIEW_PATH = "/review-damage"
MAX_DELETED = 100_000


def _plural(count, noun):
    return f"{count} {noun}" + ("" if count == 1 else "s")


def describe_scan(result):
    """One line for a finished analysis, e.g. 'Identified cotton (91.2%) with ...; 2 damage findings.'"""
    fabric = str(result.get("fabric_type") or "uncertain")[:40]
    score = result.get("fabric_confidence")
    score = f" ({score:.1f}%)" if isinstance(score, (int, float)) else ""
    details = result.get("fabric")
    unsure = isinstance(details, dict) and details.get("review_required") is True
    if fabric == "uncertain":
        text = "Could not identify the fabric"
    elif unsure:
        text = f"Fabric not confirmed; best guess {fabric}{score}"
    else:
        text = f"Identified {fabric}{score}"
    if result.get("fabric_model"):
        text += f" with {str(result['fabric_model'])[:80]}"
    return f"{text}; {_plural(len(result.get('damages') or []), 'possible damage finding')}."


def describe_review(data):
    decisions = [finding.get("confirmed") for finding in data.get("findings", [])]
    return (f"Reviewed damage on a {str(data.get('fabric_type'))[:40]} garment: "
            f"{decisions.count(True)} confirmed, {decisions.count(False)} dismissed.")


@scan_activity_bp.after_app_request
def record_scan(response):
    """Log each analysis and damage review a signed-in user asked for. Never fails the request."""
    if request.method != "POST" or request.path not in ANALYZE_PATHS | {REVIEW_PATH}:
        return response
    user, _ = g.get("_auth_user") or (None, None)
    if not user or user.get("must_change_password"):
        return response
    try:
        review = request.path == REVIEW_PATH
        action = "review_damage" if review else "scan_garment"
        body = response.get_json(silent=True) or {}
        if response.status_code == 200:
            text = describe_review(request.get_json(silent=True) or {}) if review else describe_scan(body)
            status = STATUS_SUCCESS
        else:
            text = str(body.get("error") or f"The request failed (HTTP {response.status_code}).")
            status = STATUS_FAILED
        log_activity(user, action, MODULE_SCAN, text, status)
    except Exception:
        log.warning("Could not describe a scan for the activity log")
    return response


@scan_activity_bp.post("/deleted")
def scans_deleted():
    """Body: {count, fabric_type?}. The app calls this after removing saved scans from the device."""
    from auth_routes import _require_auth

    user, error = _require_auth()
    if error:
        return error
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    count, fabric = data.get("count"), data.get("fabric_type")
    if type(count) is not int or not 1 <= count <= MAX_DELETED:
        return jsonify({"error": "Send how many scans were deleted."}), 400
    if fabric is not None and (not isinstance(fabric, str) or len(fabric) > 40):
        return jsonify({"error": "Invalid fabric type."}), 400
    if data.get("cleared") is True:
        log_activity(user, "clear_scan_history", MODULE_SCAN,
                     f"Cleared the scan history on their device ({_plural(count, 'scan')}).")
    else:
        what = f"a saved {fabric} scan" if fabric and count == 1 else _plural(count, "saved scan")
        log_activity(user, "delete_scan", MODULE_SCAN, f"Deleted {what} from their device.")
    return jsonify({"message": "Recorded."})
