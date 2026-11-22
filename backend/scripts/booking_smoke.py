"""Run authenticated booking and information checks on a temporary SQLite database."""

from __future__ import annotations

import secrets
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import hash_password
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import build_engine, get_db
from app.main import app


def check(condition: bool, label: str) -> None:
    if not condition:
        print(f"FAIL {label}")
        raise AssertionError(label)
    print(f"PASS {label}")


def main() -> None:
    original_secret = settings.jwt_secret_key
    settings.jwt_secret_key = secrets.token_urlsafe(40)
    engine = None
    temporary_directory = None
    try:
        temporary_directory = tempfile.TemporaryDirectory(
            prefix="harbour-booking-", ignore_cleanup_errors=True
        )
        with temporary_directory as folder:
            database_path = Path(folder) / "smoke.db"
            database_url = f"sqlite:///{database_path.as_posix()}"
            config = Config(str(BACKEND_ROOT / "alembic.ini"))
            config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
            config.attributes["database_url"] = database_url
            command.upgrade(config, "head")
            check(database_path.exists(), "temporary database migrated to head")

            engine = build_engine(database_url)
            factory = sessionmaker(
                bind=engine, class_=Session, expire_on_commit=False
            )

            def override_db():
                database = factory()
                try:
                    yield database
                finally:
                    database.close()

            app.dependency_overrides[get_db] = override_db
            with factory.begin() as database:
                organization_a = Organization(
                    name="Booking Smoke House",
                    slug="booking-smoke-house",
                    organization_type=OrganizationType.RESIDENTIAL,
                    settings={"timezone": "UTC"},
                )
                organization_b = Organization(
                    name="Other Smoke House",
                    slug="other-smoke-house",
                    organization_type=OrganizationType.RESIDENTIAL,
                    settings={"timezone": "UTC"},
                )
                database.add_all([organization_a, organization_b])
                database.flush()
                credentials = {
                    "manager": (
                        f"manager-{secrets.token_hex(4)}@smoke.example.test",
                        "Smoke Manager",
                    ),
                    "resident": (
                        f"resident-{secrets.token_hex(4)}@smoke.example.test",
                        "Smoke Resident",
                    ),
                    "outsider": (
                        f"outsider-{secrets.token_hex(4)}@smoke.example.test",
                        "Smoke Outsider",
                    ),
                }
                passwords = {
                    key: secrets.token_urlsafe(24) for key in credentials
                }
                users = {
                    key: User(
                        email=email,
                        full_name=name,
                        password_hash=hash_password(passwords[key]),
                    )
                    for key, (email, name) in credentials.items()
                }
                database.add_all(users.values())
                database.flush()
                memberships = (
                    (organization_a, users["manager"], MembershipRole.MANAGER),
                    (organization_a, users["resident"], MembershipRole.RESIDENT),
                    (organization_b, users["outsider"], MembershipRole.RESIDENT),
                )
                database.add_all(
                    [
                        OrganizationMembership(
                            organization_id=organization.id,
                            user_id=user.id,
                            role=role,
                            status=MembershipStatus.ACTIVE,
                        )
                        for organization, user, role in memberships
                    ]
                )
                organization_id = organization_a.id
                other_organization_id = organization_b.id

            with TestClient(app) as client:
                tokens: dict[str, str] = {}
                for key, (email, _) in credentials.items():
                    response = client.post(
                        "/api/v1/auth/login",
                        json={"email": email, "password": passwords[key]},
                    )
                    check(response.status_code == 200, f"{key} authenticates")
                    tokens[key] = response.json()["access_token"]

                headers = {
                    key: {"Authorization": f"Bearer {token}"}
                    for key, token in tokens.items()
                }
                spaces_path = f"/api/v1/organizations/{organization_id}/spaces"
                space_response = client.post(
                    spaces_path,
                    headers=headers["manager"],
                    json={
                        "name": "Smoke meeting room",
                        "room_type": "MEETING",
                        "capacity": 8,
                        "amenities": ["Screen"],
                        "is_bookable": True,
                        "is_active": True,
                    },
                )
                check(space_response.status_code == 201, "manager configures bookable space")
                room_id = space_response.json()["id"]

                start = (datetime.now(UTC) + timedelta(days=3)).replace(
                    minute=0, second=0, microsecond=0
                )
                end = start + timedelta(hours=1)
                start_local = start.strftime("%Y-%m-%dT%H:%M")
                end_local = end.strftime("%Y-%m-%dT%H:%M")
                booking_path = f"{spaces_path}/{room_id}/bookings"
                booking_response = client.post(
                    booking_path,
                    headers=headers["resident"],
                    json={
                        "start_local": start_local,
                        "end_local": end_local,
                        "purpose": "Smoke test",
                        "attendee_count": 4,
                    },
                )
                check(booking_response.status_code == 201, "resident requests a booking")
                booking_id = booking_response.json()["id"]
                check(
                    booking_response.json()["status"] == "PENDING",
                    "booking starts in pending review",
                )
                conflict = client.post(
                    booking_path,
                    headers=headers["resident"],
                    json={"start_local": start_local, "end_local": end_local},
                )
                check(conflict.status_code == 409, "overlapping booking is rejected")

                confirmed = client.post(
                    f"/api/v1/organizations/{organization_id}/bookings/{booking_id}/confirm",
                    headers=headers["manager"],
                )
                check(
                    confirmed.status_code == 200
                    and confirmed.json()["status"] == "CONFIRMED",
                    "manager confirms the pending booking",
                )
                cancelled = client.post(
                    f"/api/v1/organizations/{organization_id}/bookings/{booking_id}/manager-cancel",
                    headers=headers["manager"],
                    json={"reason": "Smoke test cleanup"},
                )
                check(
                    cancelled.status_code == 200
                    and cancelled.json()["status"] == "CANCELLED",
                    "manager cancellation records the reason",
                )
                hidden = client.get(
                    f"/api/v1/organizations/{other_organization_id}/bookings/{booking_id}",
                    headers=headers["outsider"],
                )
                check(
                    hidden.status_code == 404,
                    "other-organization booking is hidden",
                )

                info_path = f"/api/v1/organizations/{organization_id}/information"
                contact = client.post(
                    f"{info_path}/contacts",
                    headers=headers["manager"],
                    json={
                        "display_name": "Smoke office",
                        "category": "MANAGEMENT",
                    },
                )
                check(contact.status_code == 201, "manager adds a private contact draft")
                private_info = client.get(info_path, headers=headers["resident"])
                check(
                    private_info.status_code == 200
                    and private_info.json()["contacts"] == [],
                    "unpublished contact remains private",
                )
                profile = client.patch(
                    f"{info_path}/profile",
                    headers=headers["manager"],
                    json={
                        "building_name": "Smoke House",
                        "is_published": True,
                    },
                )
                check(profile.status_code == 200, "manager publishes the profile")
                published_contact = client.patch(
                    f"{info_path}/contacts/{contact.json()['id']}",
                    headers=headers["manager"],
                    json={"is_published": True},
                )
                check(published_contact.status_code == 200, "manager publishes contact")
                public_info = client.get(info_path, headers=headers["resident"])
                check(
                    public_info.status_code == 200
                    and public_info.json()["profile"]["building_name"] == "Smoke House"
                    and len(public_info.json()["contacts"]) == 1,
                    "resident sees published information",
                )
                print("Booking and organization-information smoke test passed.")
            app.dependency_overrides.clear()
            engine.dispose()
            engine = None
    finally:
        app.dependency_overrides.clear()
        if engine is not None:
            engine.dispose()
        if temporary_directory is not None:
            temporary_directory.cleanup()
        settings.jwt_secret_key = original_secret


if __name__ == "__main__":
    main()
