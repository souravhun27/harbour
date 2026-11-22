from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.enums import (
    MembershipRole,
    MembershipStatus,
    OrganizationType,
)
from app.db.models import (
    Organization,
    OrganizationContact,
    OrganizationMembership,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app


TEST_SECRET = "building-information-hub-secret-with-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'hub-tests.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], monkeypatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", TEST_SECRET)

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _token(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def actors(session_factory: sessionmaker[Session]) -> dict[str, int]:
    with session_factory() as database:
        def add_user(email: str, full_name: str) -> User:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password("hub-test-password"),
            )
            database.add(user)
            database.flush()
            return user

        organization = Organization(
            name="Harbour House",
            slug="harbour-house",
            organization_type=OrganizationType.RESIDENTIAL,
            settings={"timezone": "America/New_York"},
        )
        other_org = Organization(
            name="Other House",
            slug="other-house",
            organization_type=OrganizationType.RESIDENTIAL,
            settings={"timezone": "America/New_York"},
        )
        database.add_all([organization, other_org])
        database.flush()

        manager = add_user("manager@hub.test", "Morgan Manager")
        resident = add_user("resident@hub.test", "Riley Resident")
        staff = add_user("staff@hub.test", "Sam Staff")
        other_manager = add_user("other_mgr@hub.test", "Oscar Other")

        for org, user, role in (
            (organization, manager, MembershipRole.MANAGER),
            (organization, resident, MembershipRole.RESIDENT),
            (organization, staff, MembershipRole.STAFF),
            (other_org, other_manager, MembershipRole.MANAGER),
        ):
            database.add(
                OrganizationMembership(
                    organization_id=org.id,
                    user_id=user.id,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        database.commit()
        return {
            "organization": organization.id,
            "other_organization": other_org.id,
            "manager": manager.id,
            "resident": resident.id,
            "staff": staff.id,
            "other_manager": other_manager.id,
        }


def test_contact_addition_does_not_erase_or_reset_profile(
    client: TestClient,
    actors: dict[str, int],
) -> None:
    org_id = actors["organization"]
    mgr_headers = _token(actors["manager"])

    # 1. Manager saves building profile
    profile_res = client.patch(
        f"/api/v1/organizations/{org_id}/information/profile",
        json={
            "building_name": "Seaside Tower",
            "address": "123 Ocean Drive",
            "contact_phone": "+1 555-0100",
            "office_hours": "Mon-Fri 9am-5pm",
        },
        headers=mgr_headers,
    )
    assert profile_res.status_code == 200
    assert profile_res.json()["building_name"] == "Seaside Tower"
    assert profile_res.json()["address"] == "123 Ocean Drive"

    # 2. Manager adds a contact
    contact_res = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={
            "display_name": "Security Guard",
            "category": "SECURITY",
            "phone": "+1 555-0199",
            "is_emergency": True,
        },
        headers=mgr_headers,
    )
    assert contact_res.status_code == 201

    # 3. Verify backend profile remains intact
    manage_res = client.get(
        f"/api/v1/organizations/{org_id}/information/manage",
        headers=mgr_headers,
    )
    assert manage_res.status_code == 200
    data = manage_res.json()
    assert data["profile"]["building_name"] == "Seaside Tower"
    assert data["profile"]["address"] == "123 Ocean Drive"
    assert data["profile"]["contact_phone"] == "+1 555-0100"
    assert len(data["contacts"]) == 1
    assert data["contacts"][0]["display_name"] == "Security Guard"


def test_delete_contact_removes_only_that_contact(
    client: TestClient,
    actors: dict[str, int],
) -> None:
    org_id = actors["organization"]
    mgr_headers = _token(actors["manager"])

    # Add two contacts
    c1 = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={"display_name": "Contact One", "category": "RECEPTION"},
        headers=mgr_headers,
    ).json()
    c2 = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={"display_name": "Contact Two", "category": "MAINTENANCE"},
        headers=mgr_headers,
    ).json()

    # Delete contact 1
    del_res = client.delete(
        f"/api/v1/organizations/{org_id}/information/contacts/{c1['id']}",
        headers=mgr_headers,
    )
    assert del_res.status_code == 204

    # Verify only contact 2 remains
    manage_res = client.get(
        f"/api/v1/organizations/{org_id}/information/manage",
        headers=mgr_headers,
    )
    assert manage_res.status_code == 200
    contact_ids = [c["id"] for c in manage_res.json()["contacts"]]
    assert c1["id"] not in contact_ids
    assert c2["id"] in contact_ids


def test_publish_all_and_unpublish_workflow(
    client: TestClient,
    actors: dict[str, int],
) -> None:
    org_id = actors["organization"]
    mgr_headers = _token(actors["manager"])
    resident_headers = _token(actors["resident"])

    # Setup profile and contacts as draft
    client.patch(
        f"/api/v1/organizations/{org_id}/information/profile",
        json={"building_name": "Sunset Place"},
        headers=mgr_headers,
    )
    client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={"display_name": "Concierge", "category": "HOSPITALITY"},
        headers=mgr_headers,
    )
    client.post(
        f"/api/v1/organizations/{org_id}/information/sections",
        json={"section_type": "POLICY", "title": "Pool Rules", "content": "No diving."},
        headers=mgr_headers,
    )

    # Resident sees nothing before publishing
    r1 = client.get(
        f"/api/v1/organizations/{org_id}/information",
        headers=resident_headers,
    )
    assert r1.status_code == 200
    assert r1.json()["profile"]["building_name"] is None
    assert len(r1.json()["contacts"]) == 0
    assert len(r1.json()["sections"]) == 0

    # Manager calls publish endpoint
    pub_res = client.post(
        f"/api/v1/organizations/{org_id}/information/publish",
        headers=mgr_headers,
    )
    assert pub_res.status_code == 200
    assert pub_res.json()["profile"]["is_published"] is True
    assert pub_res.json()["contacts"][0]["is_published"] is True
    assert pub_res.json()["sections"][0]["is_published"] is True

    # Resident now sees published info
    r2 = client.get(
        f"/api/v1/organizations/{org_id}/information",
        headers=resident_headers,
    )
    assert r2.status_code == 200
    assert r2.json()["profile"]["building_name"] == "Sunset Place"
    assert len(r2.json()["contacts"]) == 1
    assert len(r2.json()["sections"]) == 1

    # Manager calls unpublish endpoint
    unpub_res = client.post(
        f"/api/v1/organizations/{org_id}/information/unpublish",
        headers=mgr_headers,
    )
    assert unpub_res.status_code == 200
    assert unpub_res.json()["profile"]["is_published"] is False

    # Resident cannot see unpublished info
    r3 = client.get(
        f"/api/v1/organizations/{org_id}/information",
        headers=resident_headers,
    )
    assert r3.status_code == 200
    assert r3.json()["profile"]["building_name"] is None


def test_tenant_isolation_on_contact_delete(
    client: TestClient,
    actors: dict[str, int],
) -> None:
    org_id = actors["organization"]
    other_org_id = actors["other_organization"]
    mgr_headers = _token(actors["manager"])
    other_mgr_headers = _token(actors["other_manager"])

    # Create contact in org 1
    c = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={"display_name": "Org 1 Contact", "category": "RECEPTION"},
        headers=mgr_headers,
    ).json()

    # Manager of other org cannot delete it
    res = client.delete(
        f"/api/v1/organizations/{other_org_id}/information/contacts/{c['id']}",
        headers=other_mgr_headers,
    )
    assert res.status_code == 404


def test_resident_cannot_publish_or_delete_contact(
    client: TestClient,
    actors: dict[str, int],
) -> None:
    org_id = actors["organization"]
    mgr_headers = _token(actors["manager"])
    resident_headers = _token(actors["resident"])

    c = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={"display_name": "Org Contact", "category": "RECEPTION"},
        headers=mgr_headers,
    ).json()

    # Resident forbidden from publish
    pub = client.post(
        f"/api/v1/organizations/{org_id}/information/publish",
        headers=resident_headers,
    )
    assert pub.status_code == 403

    # Resident forbidden from delete
    del_res = client.delete(
        f"/api/v1/organizations/{org_id}/information/contacts/{c['id']}",
        headers=resident_headers,
    )
    assert del_res.status_code == 403
