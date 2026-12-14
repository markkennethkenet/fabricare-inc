"""Email verification, forgot/reset password, admin-created accounts and the forced password change,
run end to end against an in-memory SQLite database (the routes' real SQL, %s placeholders adapted)."""
import re
import smtplib
import sqlite3
import time
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from flask import Flask
from werkzeug.security import generate_password_hash

import email_codes
import mailer
from admin_routes import admin_bp, generate_temporary_password
from auth_routes import auth_bp, password_problem
from notifications import notifications_bp

SCHEMA = """
CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, full_name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL, role TEXT NOT NULL DEFAULT 'user', email_verified BOOLEAN NOT NULL DEFAULT 1,
  must_change_password BOOLEAN NOT NULL DEFAULT 0, temp_password_expires_at INTEGER);
CREATE TABLE auth_tokens (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at INTEGER NOT NULL,
  expires_at INTEGER);
CREATE TABLE activity_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, user_name TEXT, user_email TEXT,
  user_role TEXT, action TEXT, module TEXT, description TEXT, status TEXT, ip_address TEXT, created_at INTEGER);
CREATE TABLE notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, type TEXT, title TEXT,
  body TEXT, activity_log_id INTEGER, is_read BOOLEAN NOT NULL DEFAULT 0, created_at INTEGER, read_at INTEGER);
CREATE TABLE email_codes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, purpose TEXT NOT NULL,
  code_hash TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL, used_at INTEGER);
"""


class _Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql, params=()):
        self._cursor.execute(re.sub(r"%s", "?", sql), tuple(params))

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._cursor.close()


class _Connection:
    def __init__(self, db):
        self._db = db

    def cursor(self):
        return _Cursor(self._db.cursor())


class FlowTestCase(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.executescript(SCHEMA)

        @contextmanager
        def connection(use_database=True):
            yield _Connection(self.db)
            self.db.commit()

        self.sent = []  # (kind, to, secret)
        patches = [patch(f"{module}.get_connection", connection)
                   for module in ("auth_routes", "email_codes", "activity_log", "notifications", "admin_routes")]
        patches += [
            patch("mailer.is_configured", return_value=True),
            patch("mailer.send_verification_code", lambda to, name, code, minutes: self.sent.append(("verify", to, code))),
            patch("mailer.send_password_reset_code", lambda to, name, code, minutes: self.sent.append(("reset", to, code))),
            patch("mailer.send_temporary_credentials",
                  lambda to, name, password, hours, by: self.sent.append(("credentials", to, password))),
            patch("mailer.send_password_changed", lambda to, name: self.sent.append(("changed", to, None))),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        app = Flask(__name__)
        for blueprint in (auth_bp, admin_bp, notifications_bp):
            app.register_blueprint(blueprint)
        self.client = app.test_client()

    def rows(self, sql, *params):
        return self.db.execute(sql, params).fetchall()

    def actions(self):
        return [(a, s) for a, s in self.rows("SELECT action, status FROM activity_logs ORDER BY id")]

    def last_code(self, kind):
        return [secret for k, _, secret in self.sent if k == kind][-1]

    def add_user(self, email, password, role="user", **columns):
        self.db.execute(
            "INSERT INTO users (full_name, email, password_hash, created_at, role, email_verified, "
            "must_change_password, temp_password_expires_at) VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (email.split("@")[0].title(), email, generate_password_hash(password), role,
             columns.get("email_verified", True), columns.get("must_change_password", False),
             columns.get("temp_password_expires_at")))
        self.db.commit()
        return self.rows("SELECT id FROM users WHERE email = ?", email)[0][0]

    def sign_in(self, email, password):
        return self.client.post("/auth/login", json={"email": email, "password": password})

    def bearer(self, token):
        return {"Authorization": f"Bearer {token}"}


class RegistrationVerificationTests(FlowTestCase):
    def register(self, password="garden2024"):
        return self.client.post("/auth/register", json={
            "full_name": "Uma User", "email": "Uma@Example.com", "password": password})

    def test_register_sends_a_code_and_grants_no_session(self):
        response = self.register()
        body = response.get_json()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(body["verification_required"])
        self.assertNotIn("token", body)
        self.assertEqual(self.sent[0][:2], ("verify", "uma@example.com"))
        self.assertRegex(self.sent[0][2], r"^\d{6}$")
        self.assertEqual(self.rows("SELECT email_verified FROM users"), [(0,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM notifications WHERE type = 'welcome'"), [(0,)])

    def test_unverified_account_cannot_sign_in(self):
        self.register()
        response = self.sign_in("uma@example.com", "garden2024")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.get_json()["verification_required"])
        self.assertIn(("login", "failed"), self.actions())

    def test_correct_code_verifies_signs_in_and_welcomes(self):
        self.register()
        response = self.client.post("/auth/verify-email",
                                    json={"email": "uma@example.com", "code": self.last_code("verify")})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["token"])
        self.assertTrue(response.get_json()["user"]["email_verified"])
        self.assertEqual(self.sign_in("uma@example.com", "garden2024").status_code, 200)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM notifications WHERE type = 'welcome'"), [(1,)])
        self.assertIn(("verify_email", "success"), self.actions())

    def test_code_works_once(self):
        self.register()
        code = self.last_code("verify")
        self.client.post("/auth/verify-email", json={"email": "uma@example.com", "code": code})
        again = self.client.post("/auth/verify-email", json={"email": "uma@example.com", "code": code})
        self.assertEqual(again.status_code, 409)

    def test_wrong_codes_lock_after_five_tries(self):
        self.register()
        code = self.last_code("verify")
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(email_codes.MAX_ATTEMPTS):
            self.assertEqual(self.client.post("/auth/verify-email",
                                              json={"email": "uma@example.com", "code": wrong}).status_code, 400)
        locked = self.client.post("/auth/verify-email", json={"email": "uma@example.com", "code": code})
        self.assertEqual(locked.status_code, 400)
        self.assertIn("Too many", locked.get_json()["error"])

    def test_expired_code_is_refused(self):
        self.register()
        self.db.execute("UPDATE email_codes SET expires_at = 1")
        response = self.client.post("/auth/verify-email",
                                    json={"email": "uma@example.com", "code": self.last_code("verify")})
        self.assertIn("expired", response.get_json()["error"])

    def test_resend_waits_a_minute_then_replaces_the_old_code(self):
        self.register()
        first = self.last_code("verify")
        self.assertEqual(self.client.post("/auth/resend-verification",
                                          json={"email": "uma@example.com"}).status_code, 429)
        self.db.execute("UPDATE email_codes SET created_at = created_at - 61000")
        self.assertEqual(self.client.post("/auth/resend-verification",
                                          json={"email": "uma@example.com"}).status_code, 200)
        old = self.client.post("/auth/verify-email", json={"email": "uma@example.com", "code": first})
        if first != self.last_code("verify"):
            self.assertEqual(old.status_code, 400)
        new = self.client.post("/auth/verify-email",
                               json={"email": "uma@example.com", "code": self.last_code("verify")})
        self.assertEqual(new.status_code, 200)

    def test_resend_does_not_reveal_unknown_emails(self):
        response = self.client.post("/auth/resend-verification", json={"email": "nobody@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.sent, [])

    def test_weak_password_and_bad_email_are_refused(self):
        self.assertEqual(self.register("short1").status_code, 400)
        self.assertEqual(self.register("lettersonly").status_code, 400)
        bad = self.client.post("/auth/register", json={"full_name": "A", "email": "not-an-email",
                                                       "password": "garden2024"})
        self.assertEqual(bad.status_code, 400)

    def test_no_account_is_created_when_email_is_not_set_up(self):
        with patch("mailer.is_configured", return_value=False):
            response = self.register()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM users"), [(0,)])


class ForgotPasswordTests(FlowTestCase):
    def setUp(self):
        super().setUp()
        self.user_id = self.add_user("uma@example.com", "oldpass123")

    def test_reset_with_code_changes_password_once_and_signs_out_everywhere(self):
        token = self.sign_in("uma@example.com", "oldpass123").get_json()["token"]
        same = self.client.post("/auth/forgot-password", json={"email": "uma@example.com"})
        unknown = self.client.post("/auth/forgot-password", json={"email": "nobody@example.com"})
        self.assertEqual(same.get_json(), {**same.get_json()})
        self.assertEqual(same.status_code, unknown.status_code)  # no account lookup through this form
        code = self.last_code("reset")

        reset = self.client.post("/auth/reset-password",
                                 json={"email": "uma@example.com", "code": code, "new_password": "newpass456"})
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(self.client.get("/auth/me", headers=self.bearer(token)).status_code, 401)
        self.assertEqual(self.sign_in("uma@example.com", "oldpass123").status_code, 401)
        self.assertEqual(self.sign_in("uma@example.com", "newpass456").status_code, 200)
        again = self.client.post("/auth/reset-password",
                                 json={"email": "uma@example.com", "code": code, "new_password": "other789x"})
        self.assertEqual(again.status_code, 400)
        self.assertIn(("changed", "uma@example.com", None), self.sent)
        self.assertIn(("reset_password", "success"), self.actions())
        self.assertEqual(self.rows("SELECT title FROM notifications WHERE type = 'security' ORDER BY id DESC LIMIT 1"),
                         [("New sign-in to your account",)])

    def test_reset_needs_a_strong_password_and_the_right_code(self):
        self.client.post("/auth/forgot-password", json={"email": "uma@example.com"})
        weak = self.client.post("/auth/reset-password",
                                json={"email": "uma@example.com", "code": self.last_code("reset"), "new_password": "abc"})
        self.assertEqual(weak.status_code, 400)
        wrong = self.client.post("/auth/reset-password",
                                 json={"email": "uma@example.com", "code": "12345x", "new_password": "newpass456"})
        self.assertEqual(wrong.status_code, 400)

    def test_send_failure_is_reported(self):
        with patch("mailer.send_password_reset_code", side_effect=mailer.EmailSendFailed("x")):
            response = self.client.post("/auth/forgot-password", json={"email": "uma@example.com"})
        self.assertEqual(response.status_code, 502)
        self.assertIn(("forgot_password", "failed"), self.actions())


class AdminCreatedAccountTests(FlowTestCase):
    def setUp(self):
        super().setUp()
        self.add_user("ada@example.com", "adminpass1", role="admin")
        self.admin_token = self.sign_in("ada@example.com", "adminpass1").get_json()["token"]

    def create(self, **body):
        return self.client.post("/admin/users", headers=self.bearer(self.admin_token),
                                json={"full_name": "Nia New", "email": "nia@example.com", "role": "user", **body})

    def test_admin_creates_account_and_temporary_password_is_emailed(self):
        response = self.create()
        self.assertEqual(response.status_code, 201)
        account = response.get_json()["user"]
        self.assertTrue(account["must_change_password"])
        kind, to, temporary = self.sent[-1]
        self.assertNotIn(temporary, response.get_data(as_text=True))  # only the email carries it
        self.assertEqual((kind, to), ("credentials", "nia@example.com"))
        self.assertIsNone(password_problem(temporary))
        self.assertIn(("create_user", "success"), self.actions())

    def test_first_sign_in_must_change_password_before_anything_else(self):
        self.create()
        temporary = self.last_code("credentials")
        signed_in = self.sign_in("nia@example.com", temporary)
        self.assertEqual(signed_in.status_code, 200)
        self.assertTrue(signed_in.get_json()["user"]["must_change_password"])
        headers = self.bearer(signed_in.get_json()["token"])

        blocked = self.client.get("/notifications", headers=headers)
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.get_json()["password_change_required"])
        self.assertEqual(self.client.put("/auth/profile", headers=headers,
                                         json={"full_name": "N", "email": "nia@example.com"}).status_code, 403)
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 200)

        changed = self.client.put("/auth/password", headers=headers,
                                  json={"current_password": temporary, "new_password": "mypassword9"})
        self.assertEqual(changed.status_code, 200)
        self.assertFalse(changed.get_json()["user"]["must_change_password"])
        self.assertEqual(self.client.get("/notifications", headers=headers).status_code, 200)
        self.assertEqual(self.sign_in("nia@example.com", temporary).status_code, 401)  # old one is dead
        self.assertEqual(self.rows("SELECT temp_password_expires_at FROM users WHERE email = 'nia@example.com'"),
                         [(None,)])

    def test_expired_temporary_password_is_refused_and_can_be_resent(self):
        account_id = self.create().get_json()["user"]["id"]
        temporary = self.last_code("credentials")
        self.db.execute("UPDATE users SET temp_password_expires_at = 1 WHERE id = ?", (account_id,))
        expired = self.sign_in("nia@example.com", temporary)
        self.assertEqual(expired.status_code, 401)
        self.assertIn("expired", expired.get_json()["error"])

        resent = self.client.post(f"/admin/users/{account_id}/resend-credentials", headers=self.bearer(self.admin_token))
        self.assertEqual(resent.status_code, 200)
        fresh = self.last_code("credentials")
        self.assertNotEqual(fresh, temporary)
        self.assertEqual(self.sign_in("nia@example.com", fresh).status_code, 200)

    def test_email_failure_leaves_no_account(self):
        with patch("mailer.send_temporary_credentials", side_effect=mailer.EmailSendFailed("x")):
            response = self.create()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM users WHERE email = 'nia@example.com'"), [(0,)])
        self.assertIn(("create_user", "failed"), self.actions())

    def test_only_admins_manage_users(self):
        self.add_user("uma@example.com", "userpass1")
        token = self.sign_in("uma@example.com", "userpass1").get_json()["token"]
        self.assertEqual(self.client.post("/admin/users", headers=self.bearer(token),
                                          json={"full_name": "X", "email": "x@example.com"}).status_code, 403)
        self.assertEqual(self.client.get("/admin/users", headers=self.bearer(token)).status_code, 403)
        listing = self.client.get("/admin/users?q=ada", headers=self.bearer(self.admin_token)).get_json()
        self.assertEqual([u["email"] for u in listing["users"]], ["ada@example.com"])

    def test_validation(self):
        self.assertEqual(self.create(role="owner").status_code, 400)
        self.assertEqual(self.create(email="bad").status_code, 400)
        self.assertEqual(self.create(email="ada@example.com").status_code, 409)


class HelperTests(unittest.TestCase):
    def test_temporary_passwords_are_strong_and_unambiguous(self):
        for _ in range(200):
            password = generate_temporary_password()
            self.assertEqual(len(password), 12)
            self.assertIsNone(password_problem(password))
            self.assertFalse(set(password) & set("0O1lI"))

    def test_email_escapes_text_and_embeds_the_logo(self):
        text, page = mailer.render(title="Hi <b>", intro=["<script>x</script>"], code="123456",
                                   details=(("Temporary password", "a<b"),))
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("cid:fabricare-logo", page)
        self.assertIn("123456", text)

    @patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "587", "SMTP_USER": "bot@example.com",
                               "SMTP_PASSWORD": "pw", "MAIL_FROM": "bot@example.com"})
    def test_smtp_sends_html_with_inline_logo_over_starttls(self):
        with patch("mailer.smtplib.SMTP") as smtp:
            mailer.send_verification_code("uma@example.com", "Uma", "123456", 15)
        session = smtp.return_value.__enter__.return_value
        session.starttls.assert_called_once()
        session.login.assert_called_once_with("bot@example.com", "pw")
        message = session.send_message.call_args.args[0]
        self.assertEqual(message["To"], "uma@example.com")
        self.assertIn("123456", message["Subject"])
        kinds = [part.get_content_type() for part in message.walk()]
        self.assertIn("text/html", kinds)
        self.assertIn("image/png", kinds)

    @patch.dict("os.environ", {"SMTP_HOST": "smtp.example.com"})
    def test_smtp_failure_becomes_a_safe_error(self):
        with patch("mailer.smtplib.SMTP", side_effect=OSError("connection refused to secret-host")):
            with self.assertRaises(mailer.EmailSendFailed) as caught:
                mailer.send_password_changed("uma@example.com", "Uma")
        self.assertNotIn("secret", str(caught.exception))

    @patch.dict("os.environ", {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_USER": " bot@gmail.com ",
                               "SMTP_PASSWORD": "abcd efgh ijkl mnop\n", "MAIL_FROM": "bot@gmail.com"})
    def test_gmail_login_reports_the_real_rejection_without_secrets(self):
        with patch("mailer.smtplib.SMTP") as smtp:
            session = smtp.return_value.__enter__.return_value
            session.esmtp_features = {"auth": " LOGIN PLAIN XOAUTH2"}
            mailer.send_password_changed("uma@example.com", "Uma")
            self.assertEqual((session.user, session.password), ("bot@gmail.com", "abcdefghijklmnop"))
            session.login.assert_not_called()

            session.auth.side_effect = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username bot@gmail.com refused")
            with self.assertLogs("mailer", "WARNING") as logs, self.assertRaises(mailer.EmailSendFailed):
                mailer.send_password_changed("uma@example.com", "Uma")
        line = "".join(logs.output)
        self.assertIn("SMTPAuthenticationError 535 5.7.8", line)
        self.assertNotIn("bot@gmail.com", line)
        self.assertNotIn("abcd", line)
        self.assertNotIn("not a 16-letter", line)

    def test_log_names_settings_left_as_placeholders(self):
        error = smtplib.SMTPAuthenticationError(535, b"5.7.8 refused")
        reason = mailer._failure_reason(error, "smtp.gmail.com", "your-gmail-address", "your-app-password")
        self.assertIn("SMTP_USER is not a full email address", reason)
        self.assertIn("SMTP_PASSWORD is not a 16-letter", reason)
        self.assertNotIn("your-", reason)


if __name__ == "__main__":
    unittest.main()
