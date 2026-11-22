#!/usr/bin/env python3
"""Reset Harbour HQ two-step sign-in for one HQ account (lost or new phone).

Usage (from the backend folder):  python scripts/reset_hq_two_step.py admin@example.com

The next sign-in at /hq shows a new QR code to scan. Open HQ sessions end.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.db.models import User
from app.db.session import SessionLocal
from app.services.hq_auth import reset_two_step


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    email = sys.argv[1].strip().lower()
    with SessionLocal() as database:
        user = database.scalar(select(User).where(func.lower(User.email) == email))
        if user is None or not user.is_platform_admin:
            print("No Harbour HQ account with that email.")
            return 1
        reset_two_step(database, user)
    print(f"Two-step sign-in reset for {email}. Sign in at /hq to set it up again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
