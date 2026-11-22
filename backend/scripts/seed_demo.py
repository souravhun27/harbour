"""Seed a demo organization with manager, resident and staff logins (idempotent).

Run after `alembic upgrade head`:
    python scripts/seed_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select

from app.core.security import hash_password
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import SessionLocal

PASSWORD = "Harbour-demo-password-2026"
SLUG = "demo-harbour-house"
ACCOUNTS = (
    ("demo-admin@example.test", "Demo Organization Admin", MembershipRole.ORGANIZATION_ADMIN),
    ("demo-manager@example.test", "Demo Manager", MembershipRole.MANAGER),
    ("demo-resident@example.test", "Demo Resident", MembershipRole.RESIDENT),
    ("demo-staff@example.test", "Demo Staff", MembershipRole.STAFF),
)


def main() -> None:
    with SessionLocal() as database:
        organization = database.scalar(select(Organization).where(Organization.slug == SLUG))
        if organization is None:
            organization = Organization(
                name="Demo Harbour House",
                slug=SLUG,
                organization_type=OrganizationType.RESIDENTIAL,
            )
            database.add(organization)
            database.flush()
        for email, name, role in ACCOUNTS:
            user = database.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, full_name=name, password_hash=hash_password(PASSWORD))
                database.add(user)
                database.flush()
            membership = database.scalar(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == organization.id,
                    OrganizationMembership.user_id == user.id,
                )
            )
            if membership is None:
                database.add(
                    OrganizationMembership(
                        organization_id=organization.id,
                        user_id=user.id,
                        role=role,
                        status=MembershipStatus.ACTIVE,
                    )
                )
        database.commit()
    print("Demo accounts ready (password for all):", PASSWORD)
    for email, _, role in ACCOUNTS:
        print(f"  {role.value:9} {email}")


if __name__ == "__main__":
    main()
