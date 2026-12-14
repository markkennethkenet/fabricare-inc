"""Branded FabriCare emails sent over SMTP.

Works with any SMTP provider (Gmail with an app password, Brevo, Resend, Mailtrap...). Configure:
    SMTP_HOST, SMTP_PORT (587 STARTTLS or 465 SSL), SMTP_USER, SMTP_PASSWORD, MAIL_FROM
The FabriCare logo is attached inline (cid:fabricare-logo), so it shows without hosting an image.

For local development without a provider, FABRICARE_EMAIL_CONSOLE=1 prints each email to the
server console instead of sending it. Never set it on a hosted server: codes would land in its logs.
"""
import html
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "assets" / "images" / "fabricare-icon.png"
LOGO_CID = "fabricare-logo"

# Brand colours from lib/theme/app_theme.dart.
CREAM = "#F7F2E2"
SURFACE = "#FFFCF3"
INK = "#1C1B17"
INK_SOFT = "#6F6A5C"
CORAL = "#D2502E"
BORDER = "#E3DBC2"


class EmailNotConfigured(RuntimeError):
    """No SMTP provider is configured on this server."""


class EmailSendFailed(RuntimeError):
    """The SMTP provider refused or could not be reached."""


def is_configured():
    return bool(os.environ.get("SMTP_HOST")) or os.environ.get("FABRICARE_EMAIL_CONSOLE") == "1"


def _paragraphs(lines):
    return "".join(
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;color:{INK};">{html.escape(line)}</p>'
        for line in lines)


def render(*, title, intro, code=None, code_label=None, details=(), steps=(), footer_note=""):
    """Build (plain text, HTML) for one email. Every value is escaped; nothing is trusted HTML."""
    text = [title, "", *intro]
    if code:
        text += ["", f"{code_label or 'Your code'}: {code}"]
    for label, value in details:
        text.append(f"{label}: {value}")
    if steps:
        text += ["", *[f"{i}. {step}" for i, step in enumerate(steps, 1)]]
    if footer_note:
        text += ["", footer_note]
    text += ["", "FabriCare - Know your fabric. Care for it right."]

    code_block = ""
    if code:
        code_block = f"""
        <p style="margin:6px 0 6px;font-size:13px;color:{INK_SOFT};">{html.escape(code_label or 'Your code')}</p>
        <div style="margin:0 0 18px;padding:16px;border-radius:14px;background:{CREAM};border:1px solid {BORDER};
                    font-family:'Courier New',monospace;font-size:30px;font-weight:700;letter-spacing:8px;
                    text-align:center;color:{INK};">{html.escape(code)}</div>"""
    detail_rows = "".join(
        f'<tr><td style="padding:6px 12px 6px 0;font-size:13px;color:{INK_SOFT};white-space:nowrap;">'
        f'{html.escape(label)}</td><td style="padding:6px 0;font-size:15px;font-weight:700;color:{INK};'
        f'font-family:\'Courier New\',monospace;word-break:break-all;">{html.escape(value)}</td></tr>'
        for label, value in details)
    details_block = (f'<table role="presentation" style="margin:0 0 18px;padding:12px 16px;width:100%;'
                     f'border-radius:14px;background:{CREAM};border:1px solid {BORDER};">{detail_rows}</table>'
                     if detail_rows else "")
    steps_block = ""
    if steps:
        items = "".join(f'<li style="margin:0 0 8px;font-size:14px;line-height:1.5;color:{INK};">'
                        f'{html.escape(step)}</li>' for step in steps)
        steps_block = f'<ol style="margin:0 0 18px;padding-left:20px;">{items}</ol>'
    note = (f'<p style="margin:0;font-size:13px;line-height:1.5;color:{INK_SOFT};">{html.escape(footer_note)}</p>'
            if footer_note else "")

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title></head>
<body style="margin:0;padding:0;background:{CREAM};font-family:Arial,Helvetica,sans-serif;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{CREAM};">
<tr><td align="center" style="padding:24px 12px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;">
    <tr><td style="padding:0 4px 16px;">
      <table role="presentation" cellpadding="0" cellspacing="0"><tr>
        <td><img src="cid:{LOGO_CID}" width="44" height="44" alt="FabriCare logo"
                 style="display:block;border-radius:12px;"></td>
        <td style="padding-left:10px;font-size:22px;font-weight:800;color:{INK};">Fabri<span style="color:{CORAL};">Care</span></td>
      </tr></table>
    </td></tr>
    <tr><td style="background:{SURFACE};border:1px solid {BORDER};border-radius:22px;padding:28px 24px;">
      <h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;color:{INK};">{html.escape(title)}</h1>
      {_paragraphs(intro)}
      {code_block}
      {details_block}
      {steps_block}
      {note}
    </td></tr>
    <tr><td style="padding:16px 8px 0;text-align:center;font-size:12px;line-height:1.5;color:{INK_SOFT};">
      FabriCare &middot; Know your fabric. Care for it right.<br>
      This is an automated message. Please don't reply to it.
    </td></tr>
  </table>
</td></tr></table>
</body></html>"""
    return "\n".join(text), page


def _login(smtp, user, password):
    """Sign in with AUTH PLAIN when offered, so the provider's real answer reaches the logs.

    smtplib.login() tries a second method after a rejected one, and Gmail hangs up on it: a wrong
    password then looks like a lost connection.
    """
    smtp.ehlo_or_helo_if_needed()
    if "PLAIN" in smtp.esmtp_features.get("auth", "").upper().split():
        smtp.user, smtp.password = user, password
        smtp.auth("PLAIN", smtp.auth_plain)
    else:
        smtp.login(user, password)


def _failure_reason(exc, host, user, password):
    """Why an email failed, safe to log: never an address, a password or the provider's full text."""
    reason = type(exc).__name__
    if isinstance(exc, smtplib.SMTPResponseException):
        detail = exc.smtp_error.decode("ascii", "replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
        enhanced = re.match(r"\d\.\d{1,3}\.\d{1,3}", detail)
        reason += f" {exc.smtp_code}" + (f" {enhanced.group()}" if enhanced else "")
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        reason += ". The email provider rejected SMTP_USER or SMTP_PASSWORD."
        if "@" not in user:
            reason += " SMTP_USER is not a full email address."
        if host.endswith("gmail.com") and not re.fullmatch(r"[a-z]{16}", password):
            reason += " SMTP_PASSWORD is not a 16-letter Google app password."
    return reason


def send_email(to_address, subject, text_body, html_body):
    """Send one email. Raises EmailNotConfigured or EmailSendFailed; never logs the body."""
    if os.environ.get("FABRICARE_EMAIL_CONSOLE") == "1" and not os.environ.get("SMTP_HOST"):
        print(f"\n--- EMAIL to {to_address}: {subject} ---\n{text_body}\n--- end ---\n", flush=True)
        return
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        raise EmailNotConfigured("SMTP_HOST is not set.")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "").strip()
    if host.endswith("gmail.com"):
        password = "".join(password.split())  # Google shows app passwords in groups of four
    sender = os.environ.get("MAIL_FROM", "").strip() or user

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr(("FabriCare", sender))
    message["To"] = to_address
    message["Message-ID"] = make_msgid(domain=sender.split("@")[-1] if "@" in sender else None)
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    if LOGO_PATH.exists():
        message.get_payload()[1].add_related(LOGO_PATH.read_bytes(), maintype="image", subtype="png",
                                             cid=f"<{LOGO_CID}>", filename="fabricare-logo.png")

    context = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as smtp:
                if user:
                    _login(smtp, user, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=15) as smtp:
                smtp.starttls(context=context)
                if user:
                    _login(smtp, user, password)
                smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        log.warning("Email to the %s domain failed: %s", to_address.split("@")[-1], _failure_reason(exc, host, user, password))
        raise EmailSendFailed("The email could not be sent.") from None


# ---------------------------------------------------------------- the four FabriCare emails

def send_verification_code(to_address, name, code, minutes):
    text, page = render(
        title="Verify your email",
        intro=[f"Hi {name or 'there'},",
               "Welcome to FabriCare! Enter this code in the app to verify your email and finish creating your account."],
        code=code, code_label="Verification code",
        footer_note=f"The code expires in {minutes} minutes and works once. If you didn't create a FabriCare "
                    "account, you can ignore this email.")
    send_email(to_address, f"{code} is your FabriCare verification code", text, page)


def send_password_reset_code(to_address, name, code, minutes):
    text, page = render(
        title="Reset your password",
        intro=[f"Hi {name or 'there'},",
               "We received a request to reset your FabriCare password. Enter this code in the app, then choose a "
               "new password."],
        code=code, code_label="Password reset code",
        footer_note=f"The code expires in {minutes} minutes and works once. If you didn't ask to reset your "
                    "password, ignore this email: your password stays the same.")
    send_email(to_address, f"{code} is your FabriCare password reset code", text, page)


def send_temporary_credentials(to_address, name, temporary_password, hours, invited_by):
    text, page = render(
        title="Your FabriCare account is ready",
        intro=[f"Hi {name or 'there'},",
               f"{invited_by or 'A FabriCare administrator'} created a FabriCare account for you. Sign in with "
               "these temporary details:"],
        details=(("Email", to_address), ("Temporary password", temporary_password)),
        steps=("Open the FabriCare app and choose Sign in with email.",
               "Enter your email and the temporary password above.",
               "Choose a new password when asked. You can use FabriCare once it's changed."),
        footer_note=f"The temporary password expires in {hours} hours and stops working as soon as you set "
                    "your own. If you weren't expecting this, contact your FabriCare administrator.")
    send_email(to_address, "Your FabriCare account and temporary password", text, page)


def send_password_changed(to_address, name):
    text, page = render(
        title="Your password was changed",
        intro=[f"Hi {name or 'there'},",
               "The password for your FabriCare account was just changed, and other devices were signed out."],
        footer_note="If you didn't make this change, reset your password from the sign-in screen right away "
                    "and contact your FabriCare administrator.")
    send_email(to_address, "Your FabriCare password was changed", text, page)
