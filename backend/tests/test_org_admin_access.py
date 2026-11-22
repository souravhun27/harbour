"""Organization admins hold every manager capability inside their organization.

Regression coverage for endpoints that previously rejected (403/404) or crashed
(500) for ORGANIZATION_ADMIN members while the frontend routes them there.
"""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import (
    MANAGEMENT_ROLES,
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    RoomType,
    has_management_authority,
)
from app.db.models import Notification, Organization, OrganizationMembership, Room, User
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "org-admin-access-tests-use-a-secret-with-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'org_admin_access.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)

    def override() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def world(session_factory) -> dict[str, int]:
    with session_factory() as database:
        password = hash_password("org-admin-access-password")
        org = Organization(name="Admin Org", slug="admin-org", organization_type=OrganizationType.RESIDENTIAL)
        other = Organization(name="Other Org", slug="other-org-x", organization_type=OrganizationType.RESIDENTIAL)
        database.add_all([org, other])
        database.flush()
        ids = {"org": org.id, "other": other.id}
        people = {
            "admin": (org, MembershipRole.ORGANIZATION_ADMIN),
            "resident": (org, MembershipRole.RESIDENT),
            "staff": (org, MembershipRole.STAFF),
            "other_admin": (other, MembershipRole.ORGANIZATION_ADMIN),
        }
        for key, (organization, role) in people.items():
            user = User(email=f"{key}@oaa.test", full_name=key.title(), password_hash=password, is_active=True)
            database.add(user)
            database.flush()
            ids[key] = user.id
            membership = OrganizationMembership(
                organization_id=organization.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE
            )
            database.add(membership)
            database.flush()
            ids[f"{key}_membership"] = membership.id
        room = Room(organization_id=org.id, name="Room 101", room_type=RoomType.ACCOMMODATION, capacity=2)
        database.add(room)
        database.commit()
        ids["room"] = room.id
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)}, SECRET, algorithm=JWT_ALGORITHM
    )
    return {"Authorization": f"Bearer {token}"}


def test_management_role_helper() -> None:
    assert MANAGEMENT_ROLES == {MembershipRole.OWNER, MembershipRole.MANAGER, MembershipRole.ORGANIZATION_ADMIN}
    assert has_management_authority("OWNER")
    assert has_management_authority("ORGANIZATION_ADMIN") and has_management_authority(MembershipRole.MANAGER)
    assert not has_management_authority("RESIDENT") and not has_management_authority("bogus")
    assert not has_management_authority(None)


@pytest.mark.parametrize(
    "path",
    [
        "members",
        "information",
        "information/manage",
        "information/fields",
        "information/fields/manage",
        "announcements/manage",
        "analytics",
        "analytics/insights",
        "analytics/export/maintenance",
        "buildings",
        "qr-codes",
        "qr/resources",
        "maintenance-requests",
        "bookings?manager=true",
        "conversations",
        "experience",
    ],
)
def test_org_admin_can_use_manager_endpoints(client, world, path) -> None:
    response = client.get(f"/api/v1/organizations/{world['org']}/{path}", headers=headers(world["admin"]))
    assert response.status_code == 200, (path, response.status_code, response.text[:200])


@pytest.mark.parametrize("path", ["members", "announcements/manage", "analytics", "buildings", "information/manage"])
def test_org_admin_authority_stays_inside_own_organization(client, world, path) -> None:
    response = client.get(f"/api/v1/organizations/{world['other']}/{path}", headers=headers(world["admin"]))
    assert response.status_code in {403, 404}


def test_org_admin_runs_maintenance_workflow(client, world) -> None:
    org, admin = world["org"], headers(world["admin"])
    created = client.post(
        f"/api/v1/organizations/{org}/maintenance-requests",
        json={"title": "Leaking tap", "description": "Bathroom tap drips constantly.", "category": "PLUMBING",
              "priority": "MEDIUM", "room_id": world["room"]},
        headers=headers(world["resident"]),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    detail = client.get(f"/api/v1/organizations/{org}/maintenance-requests/{request_id}", headers=admin)
    assert detail.status_code == 200
    assigned = client.post(
        f"/api/v1/organizations/{org}/maintenance-requests/{request_id}/assignments",
        json={"staff_membership_id": world["staff_membership"]},
        headers=admin,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "ASSIGNED"


def test_org_admin_publishes_announcement_and_receives_management_messages(client, world, session_factory) -> None:
    org, admin = world["org"], headers(world["admin"])
    draft = client.post(
        f"/api/v1/organizations/{org}/announcements",
        json={"title": "Water shutoff", "body": "Water will be off on Friday morning.", "category": "MAINTENANCE",
              "audience": "ALL"},
        headers=admin,
    )
    assert draft.status_code == 201, draft.text
    started = client.post(
        f"/api/v1/organizations/{org}/conversations",
        json={"subject": "Noise", "body": "Loud music after midnight."},
        headers=headers(world["resident"]),
    )
    assert started.status_code == 201, started.text
    with session_factory() as database:
        assert database.query(Notification).filter(Notification.recipient_user_id == world["admin"]).count() >= 1
