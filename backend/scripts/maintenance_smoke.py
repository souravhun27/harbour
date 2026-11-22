"""Run an authenticated maintenance workflow against a temporary SQLite database."""

from __future__ import annotations

import secrets
import sys
import tempfile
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


PASSWORD = "Harbour-smoke-password-2026"


def check(condition: bool, label: str) -> None:
    if not condition:
        print(f"FAIL {label}")
        raise AssertionError(label)
    print(f"PASS {label}")


def main() -> None:
    original_secret = settings.jwt_secret_key
    settings.jwt_secret_key = secrets.token_urlsafe(40)
    with tempfile.TemporaryDirectory(prefix="harbour-maintenance-") as folder:
        database_path = Path(folder) / "smoke.db"
        database_url = f"sqlite:///{database_path.as_posix()}"
        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        config.attributes["database_url"] = database_url
        command.upgrade(config, "head")

        engine = build_engine(database_url)
        factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)

        def override_db():
            database = factory()
            try:
                yield database
            finally:
                database.close()

        app.dependency_overrides[get_db] = override_db
        try:
            with factory.begin() as database:
                org_a = Organization(
                    name="Smoke Organization A",
                    slug="smoke-organization-a",
                    organization_type=OrganizationType.RESIDENTIAL,
                )
                org_b = Organization(
                    name="Smoke Organization B",
                    slug="smoke-organization-b",
                    organization_type=OrganizationType.RESIDENTIAL,
                )
                database.add_all([org_a, org_b])
                database.flush()
                credentials = (
                    ("smoke-manager@example.test", "Smoke Manager"),
                    ("smoke-resident@example.test", "Smoke Resident"),
                    ("smoke-staff@example.test", "Smoke Staff"),
                    ("smoke-outsider@example.test", "Smoke Outsider"),
                )
                users = {
                    email: User(
                        email=email,
                        full_name=name,
                        password_hash=hash_password(PASSWORD),
                    )
                    for email, name in credentials
                }
                database.add_all(users.values())
                database.flush()
                memberships = [
                    OrganizationMembership(
                        organization_id=org_a.id,
                        user_id=users["smoke-manager@example.test"].id,
                        role=MembershipRole.MANAGER,
                        status=MembershipStatus.ACTIVE,
                    ),
                    OrganizationMembership(
                        organization_id=org_a.id,
                        user_id=users["smoke-resident@example.test"].id,
                        role=MembershipRole.RESIDENT,
                        status=MembershipStatus.ACTIVE,
                    ),
                    OrganizationMembership(
                        organization_id=org_a.id,
                        user_id=users["smoke-staff@example.test"].id,
                        role=MembershipRole.STAFF,
                        status=MembershipStatus.ACTIVE,
                    ),
                    OrganizationMembership(
                        organization_id=org_b.id,
                        user_id=users["smoke-outsider@example.test"].id,
                        role=MembershipRole.RESIDENT,
                        status=MembershipStatus.ACTIVE,
                    ),
                ]
                database.add_all(memberships)
                database.flush()
                organization_a_id = org_a.id
                organization_b_id = org_b.id
                staff_membership_id = next(
                    membership.id
                    for membership in memberships
                    if membership.role == MembershipRole.STAFF
                )

            with TestClient(app) as client:
                tokens: dict[str, str] = {}
                for email, _ in credentials:
                    response = client.post(
                        "/api/v1/auth/login",
                        json={"email": email, "password": PASSWORD},
                    )
                    check(response.status_code == 200, f"login {email}")
                    tokens[email] = response.json()["access_token"]
                manager_headers = {
                    "Authorization": f"Bearer {tokens['smoke-manager@example.test']}"
                }
                resident_headers = {
                    "Authorization": f"Bearer {tokens['smoke-resident@example.test']}"
                }
                staff_headers = {
                    "Authorization": f"Bearer {tokens['smoke-staff@example.test']}"
                }
                outsider_headers = {
                    "Authorization": f"Bearer {tokens['smoke-outsider@example.test']}"
                }
                base_path = (
                    f"/api/v1/organizations/{organization_a_id}/maintenance-requests"
                )
                created = client.post(
                    base_path,
                    headers=resident_headers,
                    json={
                        "title": "Smoke-test light",
                        "description": "The corridor light is not working.",
                        "category": "ELECTRICAL",
                    },
                )
                check(created.status_code == 201, "resident creates request")
                request_id = created.json()["id"]
                check(created.json()["status"] == "OPEN", "request starts OPEN")
                item_path = f"{base_path}/{request_id}"

                assigned = client.post(
                    f"{item_path}/assignments",
                    headers=manager_headers,
                    json={"staff_membership_id": staff_membership_id},
                )
                check(assigned.status_code == 200, "manager assigns active staff")
                rejected = client.post(f"{item_path}/complete", headers=staff_headers)
                check(rejected.status_code == 409, "completion before start is rejected")
                still_assigned = client.get(item_path, headers=staff_headers)
                check(still_assigned.json()["status"] == "ASSIGNED", "rejected transition leaves status unchanged")
                cross_tenant = client.get(
                    f"/api/v1/organizations/{organization_b_id}/maintenance-requests/{request_id}",
                    headers=outsider_headers,
                )
                check(cross_tenant.status_code == 404, "cross-organization access is hidden")

                check(
                    client.post(f"{item_path}/start", headers=staff_headers).status_code
                    == 200,
                    "assigned staff starts work",
                )
                check(
                    client.post(
                        f"{item_path}/hold",
                        headers=staff_headers,
                        json={"note": "Waiting for a replacement bulb"},
                    ).status_code
                    == 200,
                    "staff records hold reason",
                )
                check(
                    client.post(f"{item_path}/resume", headers=staff_headers, json={}).status_code
                    == 200,
                    "staff resumes work",
                )
                completed = client.post(
                    f"{item_path}/complete",
                    headers=staff_headers,
                    json={"note": "Replaced the bulb"},
                )
                check(completed.status_code == 200, "staff completes work")
                check(
                    [row["new_status"] for row in completed.json()["status_history"]]
                    == [
                        "OPEN",
                        "ASSIGNED",
                        "IN_PROGRESS",
                        "ON_HOLD",
                        "IN_PROGRESS",
                        "COMPLETED",
                    ],
                    "timeline contains the complete status sequence",
                )
        finally:
            app.dependency_overrides.clear()
            engine.dispose()
    settings.jwt_secret_key = original_secret


if __name__ == "__main__":
    main()
