#!/usr/bin/env python3
"""Check that Harbour can send email with the settings in backend/.env.

Usage (from the backend folder):  .\\.venv\\Scripts\\python.exe scripts\\send_test_email.py you@example.com

Gmail example for backend/.env (needs 2-step verification and an *app password*
from https://myaccount.google.com/apppasswords — not your normal password):

    SMTP_HOST=smtp.gmail.com
    SMTP_PORT=587
    SMTP_USERNAME=yourname@gmail.com
    SMTP_PASSWORD=abcdefghijklmnop
    SMTP_FROM_EMAIL=Harbour <yourname@gmail.com>

Restart the backend after changing .env.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.services.email import deliver_invitation_email, email_provider


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    provider = email_provider()
    if provider is None:
        print("No email service is set up. Add the SMTP_... lines (see below) to backend/.env.")
        print(__doc__)
        return 1
    print(f"Sending a test invitation email through {provider} ({settings.smtp_host if provider == 'smtp' else provider})…")
    result = deliver_invitation_email(
        sys.argv[1], "Harbour test", "RESIDENT", f"{settings.public_app_base_url}/invite/this-is-only-a-test", "Harbour"
    )
    print({"SENT": "Sent. Check the inbox (and spam folder).",
           "FAILED": "Failed. The backend log line above says why (wrong app password, port, or blocked network)."}[result])
    return 0 if result == "SENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
