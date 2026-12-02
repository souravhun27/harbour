from email.message import EmailMessage
from email.utils import parseaddr
import logging
import smtplib
from typing import Any

import httpx

from app.core.config import settings


logger = logging.getLogger("harbour.email")


class EmailDeliveryError(RuntimeError):
    """Raised when an email cannot be delivered by the configured provider."""
    pass


def render_password_reset_email(reset_url: str) -> tuple[str, str, str]:
    """Render subject, plain text, and HTML templates for password reset."""
    app_title = settings.app_title
    expire_minutes = settings.password_reset_expire_minutes
    subject = f"[{app_title}] Reset Your Password"

    text_content = (
        f"Hello,\n\n"
        f"A password reset was requested for your account on {app_title}.\n\n"
        f"You can reset your password using the following link:\n{reset_url}\n\n"
        f"This link will expire in {expire_minutes} minutes and can only be used once.\n"
        f"If you did not request a password reset, you can safely ignore this email.\n\n"
        f"—\n{app_title}\nSpaces, running smoothly.\n"
    )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Reset Your Password</title>
</head>
<body style="margin: 0; padding: 24px 0; background-color: #f7f6f2; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #173436;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color: #f7f6f2;">
    <tr>
      <td align="center" style="padding: 16px 12px;">
        <table role="presentation" width="100%" style="max-width: 560px; background-color: #ffffff; border-radius: 8px; border: 1px solid #dfdfd6; overflow: hidden;" cellspacing="0" cellpadding="0" border="0">
          <tr>
            <td style="padding: 28px 32px; border-bottom: 1px solid #dfdfd6; background-color: #245e57;">
              <span style="font-size: 20px; font-weight: 700; color: #ffffff; letter-spacing: 0.05em; text-transform: uppercase;">{app_title}</span>
            </td>
          </tr>
          <tr>
            <td style="padding: 32px;">
              <h1 style="margin: 0 0 16px 0; font-size: 22px; font-weight: 600; color: #173436; line-height: 1.3;">Reset your password</h1>
              <p style="margin: 0 0 20px 0; font-size: 15px; line-height: 1.6; color: #586968;">
                We received a request to reset the password for your {app_title} account. Click the button below to choose a new password:
              </p>
              <table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin: 28px 0;">
                <tr>
                  <td align="center" style="border-radius: 6px; background-color: #245e57;">
                    <a href="{reset_url}" target="_blank" style="display: inline-block; padding: 12px 28px; font-size: 15px; font-weight: 600; color: #ffffff; text-decoration: none; border-radius: 6px; background-color: #245e57;">
                      Reset Password
                    </a>
                  </td>
                </tr>
              </table>
              <p style="margin: 20px 0 8px 0; font-size: 13px; line-height: 1.5; color: #7c8985;">
                This link will expire in {expire_minutes} minutes and can only be used once.
              </p>
              <p style="margin: 0 0 24px 0; font-size: 13px; line-height: 1.5; color: #7c8985;">
                If you did not request this, you can safely ignore this email. Your password will remain unchanged.
              </p>
              <hr style="border: none; border-top: 1px solid #dfdfd6; margin: 24px 0;" />
              <p style="margin: 0; font-size: 12px; line-height: 1.5; color: #7c8985; word-break: break-all;">
                If the button above does not work, copy and paste this URL into your browser:<br />
                <a href="{reset_url}" style="color: #245e57; text-decoration: underline;">{reset_url}</a>
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding: 16px 32px; background-color: #f7f6f2; border-top: 1px solid #dfdfd6; font-size: 12px; color: #7c8985; text-align: center;">
              {app_title} — Spaces, running smoothly.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return subject, text_content, html_content


def send_email_via_resend(
    recipient_email: str,
    subject: str,
    text_content: str,
    html_content: str | None = None,
) -> str:
    """Send an email using Resend REST API."""
    if not settings.resend_api_key:
        raise EmailDeliveryError("RESEND_API_KEY is not configured")

    payload: dict[str, Any] = {
        "from": settings.effective_email_from,
        "to": [recipient_email],
        "subject": subject,
        "text": text_content,
    }
    if html_content:
        payload["html"] = html_content

    try:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=10.0,
        )
    except httpx.RequestError as exc:
        logger.error(
            "Network error connecting to Resend API for %s: %s",
            recipient_email,
            type(exc).__name__,
        )
        raise EmailDeliveryError("Failed to deliver email due to a network connection error") from exc

    if response.status_code >= 400:
        logger.error(
            "Resend API error (HTTP %d) for %s: %s",
            response.status_code,
            recipient_email,
            response.text[:200],
        )
        raise EmailDeliveryError(
            f"Email provider rejected sending request (status {response.status_code})"
        )

    data = response.json() if response.text else {}
    message_id = str(data.get("id", "resend-delivered"))
    logger.info("Password reset email sent via Resend to %s (id: %s)", recipient_email, message_id)
    return message_id


def send_email_via_smtp(
    recipient_email: str,
    subject: str,
    text_content: str,
    html_content: str | None = None,
) -> bool:
    """Send an email using standard SMTP with optional TLS and authentication."""
    if not settings.smtp_host:
        raise EmailDeliveryError("SMTP host is not configured")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.effective_email_from
    msg["To"] = recipient_email
    msg.set_content(text_content)
    if html_content:
        msg.add_alternative(html_content, subtype="html")

    try:
        if settings.smtp_port == 465:
            # Port 465 = SMTP over SSL from the start (some providers only offer this).
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                if settings.smtp_username and settings.smtp_password:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        elif settings.smtp_use_tls:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                server.starttls()
                if settings.smtp_username and settings.smtp_password:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                if settings.smtp_username and settings.smtp_password:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        logger.info("Password reset email sent via SMTP to %s", recipient_email)
        return True
    except Exception as exc:
        logger.error(
            "Failed to send email via SMTP to %s: %s (%s)",
            recipient_email,
            type(exc).__name__,
            str(exc)[:200],
        )
        raise EmailDeliveryError(f"Failed to deliver email via SMTP: {type(exc).__name__}") from exc


def send_email_via_brevo(
    recipient_email: str,
    subject: str,
    text_content: str,
    html_content: str | None = None,
) -> str:
    """Send an email with the Brevo HTTPS API (no SMTP port needed)."""
    if not settings.brevo_api_key:
        raise EmailDeliveryError("BREVO_API_KEY is not configured")
    sender_name, sender_email = parseaddr(settings.effective_email_from)
    if not sender_email or "@" not in sender_email:
        raise EmailDeliveryError("EMAIL_FROM must contain the sender's email address")
    payload: dict[str, Any] = {
        "sender": {"name": sender_name or settings.app_title, "email": sender_email},
        "to": [{"email": recipient_email}],
        "subject": subject,
        "textContent": text_content,
    }
    if html_content:
        payload["htmlContent"] = html_content
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key, "accept": "application/json"},
            json=payload,
            timeout=10.0,
        )
    except httpx.RequestError as exc:
        logger.error("Network error connecting to Brevo for %s: %s", recipient_email, type(exc).__name__)
        raise EmailDeliveryError("Failed to deliver email due to a network connection error") from exc
    if response.status_code >= 400:
        logger.error("Brevo API error (HTTP %d) for %s: %s", response.status_code, recipient_email, response.text[:200])
        raise EmailDeliveryError(brevo_error_hint(response.status_code, response.text))
    data = response.json() if response.text else {}
    message_id = str(data.get("messageId", "brevo-delivered"))
    logger.info("Email sent via Brevo to %s (id: %s)", recipient_email, message_id)
    return message_id


def brevo_error_hint(status_code: int, body: str) -> str:
    """Turn a Brevo refusal into a fix the workspace owner can act on."""
    text = (body or "").lower()
    if "ip" in text and ("unrecognised" in text or "unrecognized" in text or "authori" in text):
        return (
            "Brevo blocked this server's IP address. In Brevo open Settings → Security → "
            "Authorised IPs and deactivate IP blocking."
        )
    if "sender" in text or "from" in text and "valid" in text:
        return (
            "Brevo doesn't accept the sender address. EMAIL_FROM must use a sender that is "
            "Verified in Brevo (Settings → Senders, domains, IPs)."
        )
    if "not activated" in text or "not yet activated" in text or "suspended" in text or "account" in text and "activat" in text:
        return (
            "Your Brevo account can't send transactional email yet. Verify your phone in Brevo "
            "and complete any account-activation step it shows, then try again."
        )
    if status_code == 401:
        return "Brevo rejected the API key. Check BREVO_API_KEY: it must be an API key starting with xkeysib-."
    if status_code == 403 or "permission" in text:
        return (
            "The Brevo API key isn't allowed to send email. Create a key with "
            "Transactional email set to All."
        )
    return f"Brevo refused the email (HTTP {status_code}). Check the Render logs for Brevo's message."


def _send_with(provider: str, recipient_email: str, subject: str, text_content: str, html_content: str | None) -> None:
    if provider == "resend":
        send_email_via_resend(recipient_email, subject, text_content, html_content)
    elif provider == "brevo":
        send_email_via_brevo(recipient_email, subject, text_content, html_content)
    else:
        send_email_via_smtp(recipient_email, subject, text_content, html_content)


def send_password_reset_email(recipient_email: str, reset_url: str) -> bool:
    """Send a password reset email using the preferred transactional email provider."""
    subject, text_content, html_content = render_password_reset_email(reset_url)

    provider = email_provider()
    if provider is not None:
        _send_with(provider, recipient_email, subject, text_content, html_content)
        return True

    if settings.is_production:
        logger.error("No transactional email provider (Resend or SMTP) configured in production")
        raise EmailDeliveryError("Email delivery service is not configured")

    logger.info(
        "Password reset email simulated for %s (no provider configured in development mode). Reset URL: %s",
        recipient_email,
        reset_url,
    )
    return True


def render_invitation_email(
    org_name: str,
    role: str,
    invite_url: str,
    invited_by_name: str | None = None,
) -> tuple[str, str, str]:
    """Render subject, plain text, and HTML templates for an organization invitation."""
    app_title = settings.app_title
    expire_days = getattr(settings, "invitation_expire_days", 7)

    role_display_map = {
        "OWNER": "Owner",
        "ORGANIZATION_ADMIN": "Co-admin",
        "MANAGER": "Manager",
        "STAFF": "Maintenance Staff",
        "RESIDENT": "Resident",
    }
    role_display = role_display_map.get(role, role.replace("_", " ").title())

    inviter_text = f" by {invited_by_name}" if invited_by_name else ""
    subject = f"[{app_title}] Invitation to join {org_name} as {role_display}"

    text_content = (
        f"Hello,\n\n"
        f"You have been invited{inviter_text} to join {org_name} as a {role_display} on {app_title}.\n\n"
        f"To accept this invitation and access your organization workspace, click the link below:\n{invite_url}\n\n"
        f"This invitation link will expire in {expire_days} days.\n"
        f"If you were not expecting this invitation, you can safely ignore this email.\n\n"
        f"—\n{app_title}\nSpaces, running smoothly.\n"
    )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Invitation to {org_name}</title>
</head>
<body style="margin: 0; padding: 24px 0; background-color: #f7f6f2; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #173436;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color: #f7f6f2;">
    <tr>
      <td align="center" style="padding: 16px 12px;">
        <table role="presentation" width="100%" style="max-width: 560px; background-color: #ffffff; border-radius: 8px; border: 1px solid #dfdfd6; overflow: hidden;" cellspacing="0" cellpadding="0" border="0">
          <tr>
            <td style="padding: 28px 32px; border-bottom: 1px solid #dfdfd6; background-color: #245e57;">
              <span style="font-size: 20px; font-weight: 700; color: #ffffff; letter-spacing: 0.05em; text-transform: uppercase;">{app_title}</span>
            </td>
          </tr>
          <tr>
            <td style="padding: 32px;">
              <h1 style="margin: 0 0 16px 0; font-size: 22px; font-weight: 600; color: #173436; line-height: 1.3;">You're invited to {org_name}</h1>
              <p style="margin: 0 0 20px 0; font-size: 15px; line-height: 1.6; color: #586968;">
                You have been invited{inviter_text} to join <strong>{org_name}</strong> on {app_title} as an <strong>{role_display}</strong>.
              </p>
              <table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin: 28px 0;">
                <tr>
                  <td align="center" style="border-radius: 6px; background-color: #245e57;">
                    <a href="{invite_url}" target="_blank" style="display: inline-block; padding: 12px 28px; font-size: 15px; font-weight: 600; color: #ffffff; text-decoration: none; border-radius: 6px; background-color: #245e57;">
                      Accept Invitation
                    </a>
                  </td>
                </tr>
              </table>
              <p style="margin: 20px 0 8px 0; font-size: 13px; line-height: 1.5; color: #7c8985;">
                This link will expire in {expire_days} days and can only be used once.
              </p>
              <p style="margin: 0 0 24px 0; font-size: 13px; line-height: 1.5; color: #7c8985;">
                If you were not expecting this invitation, you can safely ignore this email.
              </p>
              <hr style="border: none; border-top: 1px solid #dfdfd6; margin: 24px 0;" />
              <p style="margin: 0; font-size: 12px; line-height: 1.5; color: #7c8985; word-break: break-all;">
                If the button above does not work, copy and paste this URL into your browser:<br />
                <a href="{invite_url}" style="color: #245e57; text-decoration: underline;">{invite_url}</a>
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding: 16px 32px; background-color: #f7f6f2; border-top: 1px solid #dfdfd6; font-size: 12px; color: #7c8985; text-align: center;">
              {app_title} — Spaces, running smoothly.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return subject, text_content, html_content


def email_provider() -> str | None:
    """Which email service is set up: "resend", "brevo", "smtp" or None."""
    if settings.resend_api_key:
        return "resend"
    if settings.brevo_api_key:
        return "brevo"
    if settings.smtp_host:
        return "smtp"
    return None


def deliver_invitation_email(
    recipient_email: str,
    org_name: str,
    role: str,
    invite_url: str,
    invited_by_name: str | None = None,
) -> str:
    """Send an invitation email. Returns "SENT", "FAILED:<reason>" or "NOT_CONFIGURED".

    Without an email service in backend/.env nothing is sent; the inviter gets
    the link in the app to share themselves (the link is never logged: it holds
    a single-use secret).
    """
    subject, text_content, html_content = render_invitation_email(
        org_name=org_name,
        role=role,
        invite_url=invite_url,
        invited_by_name=invited_by_name,
    )
    provider = email_provider()
    if provider is None:
        logger.warning(
            "Invitation email NOT sent to %s: no email service configured (set BREVO_API_KEY, RESEND_API_KEY or SMTP_HOST)",
            recipient_email,
        )
        return "NOT_CONFIGURED"
    try:
        _send_with(provider, recipient_email, subject, text_content, html_content)
    except Exception as exc:
        logger.error("Failed to deliver invitation email via %s to %s: %s", provider, recipient_email, exc)
        reason = str(exc) if isinstance(exc, EmailDeliveryError) else type(exc).__name__
        return f"FAILED:{reason}"
    logger.info("Invitation email sent via %s to %s", provider, recipient_email)
    return "SENT"


def send_invitation_email(
    recipient_email: str,
    org_name: str,
    role: str,
    invite_url: str,
    invited_by_name: str | None = None,
) -> bool:
    """Compatibility wrapper: True unless a configured provider failed."""
    return not deliver_invitation_email(recipient_email, org_name, role, invite_url, invited_by_name).startswith("FAILED")


# ---------------------------------------------------------------- update emails
# Short "your request changed" emails. They are queued on the database session
# and sent in the background only after the change is committed, so a slow or
# failing email service never slows down or breaks the action itself.


def render_update_email(heading: str, detail: str, link: str) -> tuple[str, str, str]:
    from html import escape

    app_title = settings.app_title.replace(" API", "")
    subject = f"[{app_title}] {heading}"
    text = f"{heading}\n\n{detail}\n\nOpen Harbour: {link}\n\n—\n{app_title}\nSpaces, running smoothly.\n"
    html = f"""<!DOCTYPE html>
<html lang="en"><body style="margin:0;padding:24px 0;background:#f7f6f2;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#173436;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr><td align="center" style="padding:16px 12px;">
<table role="presentation" width="100%" style="max-width:520px;background:#fffefa;border:1px solid #dfdfd6;border-radius:12px;" cellspacing="0" cellpadding="0" border="0">
<tr><td style="padding:28px 32px;">
<p style="margin:0 0 6px;font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#586968;">{escape(app_title)}</p>
<h1 style="margin:0 0 12px;font-size:20px;line-height:1.3;">{escape(heading)}</h1>
<p style="margin:0 0 22px;font-size:15px;line-height:1.6;color:#264548;">{escape(detail)}</p>
<a href="{escape(link)}" style="display:inline-block;padding:11px 22px;border-radius:8px;background:#245e57;color:#fff;text-decoration:none;font-weight:600;font-size:14px;">Open Harbour</a>
</td></tr></table></td></tr></table></body></html>"""
    return subject, text, html


def queue_update_email(database: Any, recipient_email: str | None, heading: str, detail: str, path: str) -> None:
    """Send an update email after the current transaction commits (if email is set up)."""
    if not recipient_email or email_provider() is None:
        return
    import threading

    from sqlalchemy import event

    link = f"{settings.effective_frontend_url}{path}"
    subject, text, html = render_update_email(heading, detail, link)

    def deliver() -> None:
        try:
            _send_with(email_provider() or "", recipient_email, subject, text, html)
            logger.info("Update email sent to %s: %s", recipient_email, heading)
        except Exception as exc:  # an email problem must never surface to the user
            logger.warning("Update email to %s failed: %s", recipient_email, exc)

    def after_commit(_session: Any) -> None:
        if event.contains(database, "after_soft_rollback", after_rollback):
            event.remove(database, "after_soft_rollback", after_rollback)
        threading.Thread(target=deliver, name="harbour-update-email", daemon=True).start()

    def after_rollback(_session: Any, _previous_transaction: Any = None) -> None:
        # The change was undone: forget the email so a later commit can't send it.
        if event.contains(database, "after_commit", after_commit):
            event.remove(database, "after_commit", after_commit)

    # Make sure a transaction is open so a rollback is always seen.
    database.connection()
    event.listen(database, "after_commit", after_commit, once=True)
    event.listen(database, "after_soft_rollback", after_rollback, once=True)
