"""One-time 6-digit email codes for sign-up verification and password reset.

Codes are stored as SHA-256 hashes, expire after CODE_MINUTES, work once, and lock after
MAX_ATTEMPTS wrong guesses. Issuing a new code retires the previous ones, and a code can be
re-sent at most once per RESEND_SECONDS.
"""
import hashlib
import hmac
import secrets
import time

from database import get_connection

VERIFY = "verify"
RESET = "reset"
CODE_MINUTES = 15
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60


class CodeError(ValueError):
    """The code is wrong, used, expired or locked. The message is safe to show."""


class TooSoon(ValueError):
    def __init__(self, seconds):
        super().__init__(f"Please wait {seconds} seconds before asking for another code.")
        self.seconds = seconds


def _now():
    return int(time.time() * 1000)


def _hash(user_id, purpose, code):
    return hashlib.sha256(f"{user_id}:{purpose}:{code}".encode()).hexdigest()


def issue_code(user_id, purpose):
    """Create a new code for the user (retiring older ones) and return it in plain text."""
    now = _now()
    with get_connection() as conn:
        cursor = conn.cursor()
        # Lock the account's row first, so simultaneous requests can't all pass the check below.
        cursor.execute("UPDATE users SET email = email WHERE id = %s", (user_id,))
        cursor.execute(
            "SELECT MAX(created_at) FROM email_codes WHERE user_id = %s AND purpose = %s",
            (user_id, purpose))
        last = cursor.fetchone()[0]
        if last is not None and now - last < RESEND_SECONDS * 1000:
            cursor.close()
            raise TooSoon(max(1, RESEND_SECONDS - (now - last) // 1000))
        code = f"{secrets.randbelow(1_000_000):06d}"
        cursor.execute(
            "UPDATE email_codes SET used_at = %s WHERE user_id = %s AND purpose = %s AND used_at IS NULL",
            (now, user_id, purpose))
        cursor.execute(
            "INSERT INTO email_codes (user_id, purpose, code_hash, attempts, created_at, expires_at) "
            "VALUES (%s, %s, %s, 0, %s, %s)",
            (user_id, purpose, _hash(user_id, purpose, code), now, now + CODE_MINUTES * 60 * 1000))
        cursor.close()
    return code


def consume_code(user_id, purpose, code):
    """Check the latest active code and mark it used. Raises CodeError if it doesn't match."""
    code = (code or "").strip().replace(" ", "")
    if not (len(code) == 6 and code.isdigit()):
        raise CodeError("Enter the 6-digit code from the email.")
    now = _now()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, code_hash, attempts, expires_at FROM email_codes "
            "WHERE user_id = %s AND purpose = %s AND used_at IS NULL ORDER BY id DESC LIMIT 1",
            (user_id, purpose))
        row = cursor.fetchone()
        if row is None:
            cursor.close()
            raise CodeError("This code is no longer valid. Ask for a new one.")
        code_id, stored, attempts, expires_at = row
        if expires_at <= now:
            cursor.close()
            raise CodeError("This code has expired. Ask for a new one.")
        if attempts >= MAX_ATTEMPTS:
            cursor.close()
            raise CodeError("Too many wrong tries. Ask for a new code.")
        if not hmac.compare_digest(stored, _hash(user_id, purpose, code)):
            cursor.execute("UPDATE email_codes SET attempts = attempts + 1 WHERE id = %s", (code_id,))
            cursor.close()
            left = MAX_ATTEMPTS - attempts - 1
            raise CodeError("That code is incorrect." + (f" {left} tries left." if left else " Ask for a new code."))
        cursor.execute("UPDATE email_codes SET used_at = %s WHERE id = %s AND used_at IS NULL", (now, code_id))
        claimed = cursor.rowcount
        cursor.close()
    if not claimed:  # another request used it first
        raise CodeError("This code has already been used. Ask for a new one.")
