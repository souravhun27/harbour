from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import build_engine, get_db
from app.main import app


TEST_SECRET = "organization-api-tests-use-a-secret-with-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'organization-tests.db'}")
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


def add_user(
    database: Session,
    email: str,
    full_name: str,
    *,
    platform_admin: bool = False,
) -> User:
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password("organization-test-password"),
        is_platform_admin=platform_admin,
    )
    database.add(user)
    database.flush()
    return user


def add_organization(
    database: Session,
    name: str,
    slug: str,
    user: User,
    role: MembershipRole,
    *,
    active: bool = True,
) -> tuple[Organization, OrganizationMembership]:
    organization = Organization(
        name=name,
        slug=slug,
        organization_type=OrganizationType.RESIDENTIAL,
        is_active=active,
    )
    database.add(organization)
    database.flush()
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role=role,
        status=MembershipStatus.ACTIVE,
    )
    database.add(membership)
    database.flush()
    return organization, membership


def bearer(user_id: int) -> dict[str, str]:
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


def seeded_roles(
    session_factory: sessionmaker[Session],
) -> dict[str, int]:
    with session_factory() as database:
        manager = add_user(database, "manager@example.test", "Manager")
        resident = add_user(database, "resident@example.test", "Resident")
        staff = add_user(database, "staff@example.test", "Staff")
        outsider = add_user(database, "outsider@example.test", "Outsider")
        admin = add_user(
            database, "platform@example.test", "Platform Admin", platform_admin=True
        )
        organization_a, manager_membership = add_organization(
            database, "North Building", "north-building", manager, MembershipRole.MANAGER
        )
        owner = add_user(database, "owner@example.test", "Owner")
        owner_membership = OrganizationMembership(
            organization_id=organization_a.id,
            user_id=owner.id,
            role=MembershipRole.ORGANIZATION_ADMIN,
            status=MembershipStatus.ACTIVE,
        )
        database.add(owner_membership)
        database.flush()
        _, resident_membership = add_organization(
            database, "West Residence", "west-residence", resident, MembershipRole.RESIDENT
        )
        _, staff_membership = add_organization(
            database, "Staff House", "staff-house", staff, MembershipRole.STAFF
        )
        database.commit()
        return {
            "manager": manager.id,
            "owner": owner.id,
            "owner_membership": owner_membership.id,
            "resident": resident.id,
            "staff": staff.id,
            "outsider": outsider.id,
            "admin": admin.id,
            "organization_a": organization_a.id,
            "manager_membership": manager_membership.id,
            "resident_membership": resident_membership.id,
            "staff_membership": staff_membership.id,
        }


def test_org_admin_can_create_new_organization_and_becomes_its_admin(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    assert client.post(
        "/api/v1/organizations",
        json={"name": "Manager Spaces", "organization_type": "COWORKING"},
        headers=bearer(ids["manager"]),
    ).status_code == 403
    response = client.post(
        "/api/v1/organizations",
        json={
            "name": "  Commercial Spaces  ",
            "organization_type": "COWORKING",
        },
        headers=bearer(ids["owner"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Commercial Spaces"
    assert body["slug"] == "commercial-spaces"
    assert body["organization_type"] == "COWORKING"
    assert body["member_count"] == 1
    assert body["active_manager_count"] == 0
    with session_factory() as database:
        membership = database.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == body["id"]
            )
        )
        assert membership is not None
        assert membership.user_id == ids["owner"]
        assert membership.role == MembershipRole.OWNER  # v2: creator owns the new workspace


def test_organization_slug_generation_normalizes_accents(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    response = client.post(
        "/api/v1/organizations",
        json={"name": "Café Résidence", "organization_type": "RESIDENTIAL"},
        headers=bearer(ids["owner"]),
    )

    assert response.status_code == 201
    assert response.json()["slug"] == "cafe-residence"


@pytest.mark.parametrize("user_kind", ["resident", "staff", "outsider"])
def test_non_manager_cannot_create_organization(
    client: TestClient,
    session_factory: sessionmaker[Session],
    user_kind: str,
) -> None:
    ids = seeded_roles(session_factory)
    response = client.post(
        "/api/v1/organizations",
        json={"name": "New Site", "organization_type": "RESIDENTIAL"},
        headers=bearer(ids[user_kind]),
    )

    assert response.status_code == 403
    with session_factory() as database:
        assert database.scalar(
            select(Organization.id).where(Organization.slug == "new-site")
        ) is None


def test_platform_admin_can_create_organization_and_duplicate_slug_conflicts(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    payload = {
        "name": "Harbour General",
        "organization_type": "OTHER",
        "slug": "  HARBOUR-GENERAL ",
    }
    first = client.post(
        "/api/v1/organizations", json=payload, headers=bearer(ids["admin"])
    )
    duplicate = client.post(
        "/api/v1/organizations", json=payload, headers=bearer(ids["admin"])
    )

    assert first.status_code == 201
    assert first.json()["slug"] == "harbour-general"
    assert duplicate.status_code == 409
    with session_factory() as database:
        assert (
            database.scalar(
                select(Organization.id).where(
                    Organization.slug == "harbour-general"
                )
            )
            is not None
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "   ", "organization_type": "RESIDENTIAL"},
        {"name": "Valid", "organization_type": "UNSUPPORTED"},
        {"name": "Valid", "organization_type": "RESIDENTIAL", "is_active": False},
        {
            "name": "Valid",
            "organization_type": "RESIDENTIAL",
            "slug": "spaces/other",
        },
        {
            "name": "Valid",
            "organization_type": "RESIDENTIAL",
            "is_platform_admin": True,
        },
    ],
)
def test_organization_creation_rejects_invalid_and_privileged_fields(
    client: TestClient,
    session_factory: sessionmaker[Session],
    payload: dict[str, object],
) -> None:
    ids = seeded_roles(session_factory)
    response = client.post(
        "/api/v1/organizations", json=payload, headers=bearer(ids["manager"])
    )

    assert response.status_code == 422


def test_registration_behavior_remains_separate_from_existing_organization_join(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    seeded_roles(session_factory)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "New User",
            "email": "new@example.test",
            "password": "a-long-registration-password",
            "organization_name": "North Building",
            "organization_type": "RESIDENTIAL",
        },
    )

    assert response.status_code == 409
    with session_factory() as database:
        assert database.scalar(
            select(User.id).where(User.email == "new@example.test")
        ) is None
        assert database.query(Organization).count() == 3


def test_me_and_organization_details_are_tenant_scoped(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    with session_factory() as database:
        manager = database.get(User, ids["manager"])
        assert manager is not None
        second, _ = add_organization(
            database, "Second Building", "second-building", manager, MembershipRole.RESIDENT
        )
        database.commit()
        second_id = second.id

    manager_orgs = client.get(
        "/api/v1/organizations/me", headers=bearer(ids["manager"])
    )
    assert manager_orgs.status_code == 200
    assert {item["organization_slug"] for item in manager_orgs.json()} == {
        "north-building",
        "second-building",
    }
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}",
        headers=bearer(ids["manager"]),
    ).status_code == 200
    assert client.get(
        f"/api/v1/organizations/{second_id}",
        headers=bearer(ids["outsider"]),
    ).status_code == 404
    assert client.get(
        f"/api/v1/organizations/{second_id}/settings",
        headers=bearer(ids["outsider"]),
    ).status_code == 404
    assert client.patch(
        f"/api/v1/organizations/{second_id}/settings",
        json={"timezone": "Europe/Paris"},
        headers=bearer(ids["manager"]),
    ).status_code == 403
    assert client.get(
        f"/api/v1/organizations/{second_id}/members",
        headers=bearer(ids["manager"]),
    ).status_code == 403


def test_managers_update_valid_settings_but_residents_and_staff_cannot(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    with session_factory() as database:
        for key, role in (
            ("resident", MembershipRole.RESIDENT),
            ("staff", MembershipRole.STAFF),
        ):
            database.add(
                OrganizationMembership(
                    organization_id=ids["organization_a"],
                    user_id=ids[key],
                    role=role,
                )
            )
        database.commit()
    path = f"/api/v1/organizations/{ids['organization_a']}/settings"
    patch = {
        "timezone": "America/Los_Angeles",
        "default_language": "en-US",
        "contact_email": "  CONTACT@EXAMPLE.TEST ",
    }
    assert client.get(path, headers=bearer(ids["resident"])).json() == {
        "timezone": "UTC",
        "default_language": "en",
        "contact_email": None,
    }
    assert client.patch(path, json=patch, headers=bearer(ids["manager"])).status_code == 403
    response = client.patch(path, json=patch, headers=bearer(ids["owner"]))
    assert response.status_code == 200
    assert response.json() == {
        "timezone": "America/Los_Angeles",
        "default_language": "en-US",
        "contact_email": "contact@example.test",
    }
    assert client.patch(
        path, json={"timezone": "Europe/Paris"}, headers=bearer(ids["resident"])
    ).status_code == 403
    assert client.patch(
        path, json={"timezone": "Europe/Paris"}, headers=bearer(ids["staff"])
    ).status_code == 403

    with session_factory() as database:
        organization = database.get(Organization, ids["organization_a"])
        assert organization is not None
        assert organization.settings["timezone"] == "America/Los_Angeles"


@pytest.mark.parametrize(
    "payload",
    [
        {"timezone": "Not/AZone"},
        {"default_language": "not_a_language"},
        {"contact_email": "not-an-email"},
        {"is_active": False},
        {"is_platform_admin": True},
        {"default_language": None},
    ],
)
def test_settings_reject_invalid_and_internal_fields(
    client: TestClient,
    session_factory: sessionmaker[Session],
    payload: dict[str, object],
) -> None:
    ids = seeded_roles(session_factory)
    response = client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/settings",
        json=payload,
        headers=bearer(ids["owner"]),
    )
    assert response.status_code == 422


def test_manager_updates_organization_but_slug_conflict_is_safe(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    assert client.patch(
        f"/api/v1/organizations/{ids['organization_a']}",
        json={"name": "Manager Rename"},
        headers=bearer(ids["manager"]),
    ).status_code == 403
    response = client.patch(
        f"/api/v1/organizations/{ids['organization_a']}",
        json={"name": "North Campus", "organization_type": "COWORKING"},
        headers=bearer(ids["owner"]),
    )
    assert response.status_code == 200
    assert response.json()["name"] == "North Campus"
    assert response.json()["organization_type"] == "COWORKING"

    with session_factory() as database:
        organization, _ = add_organization(
            database,
            "Existing",
            "existing-slug",
            database.get(User, ids["manager"]),
            MembershipRole.RESIDENT,
        )
        database.commit()
        existing_id = organization.id
    conflict = client.patch(
        f"/api/v1/organizations/{ids['organization_a']}",
        json={"slug": "existing-slug"},
        headers=bearer(ids["owner"]),
    )
    assert conflict.status_code == 409
    assert client.patch(
        f"/api/v1/organizations/{existing_id}",
        json={"name": "Not allowed"},
        headers=bearer(ids["resident"]),
    ).status_code == 404


def test_manager_membership_management_is_scoped_and_role_safe(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    with session_factory() as database:
        for key, role in (
            ("resident", MembershipRole.RESIDENT),
            ("staff", MembershipRole.STAFF),
        ):
            database.add(
                OrganizationMembership(
                    organization_id=ids["organization_a"],
                    user_id=ids[key],
                    role=role,
                )
            )
        database.commit()
    path = f"/api/v1/organizations/{ids['organization_a']}/members"
    response = client.get(path, headers=bearer(ids["manager"]))
    assert response.status_code == 200
    assert {member["email"] for member in response.json()} == {
        "manager@example.test",
        "owner@example.test",
        "resident@example.test",
        "staff@example.test",
    }

    assert client.get(
        path, headers=bearer(ids["resident"])
    ).status_code == 403
    assert client.get(path, headers=bearer(ids["staff"])).status_code == 403
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}/members",
        headers=bearer(ids["outsider"]),
    ).status_code == 404
    cross_tenant = client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['staff_membership']}",
        json={"role": "MANAGER"},
        headers=bearer(ids["owner"]),
    )
    assert cross_tenant.status_code == 404
    assert client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['manager_membership']}",
        json={"role": "STAFF"},
        headers=bearer(ids["owner"]),
    ).status_code == 409
    assert client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['manager_membership']}",
        json={"role": "ADMIN"},
        headers=bearer(ids["owner"]),
    ).status_code == 422
    assert client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['manager_membership']}",
        json={"role": "MANAGER", "is_platform_admin": True},
        headers=bearer(ids["owner"]),
    ).status_code == 422
    assert client.post(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['manager_membership']}/deactivate",
        headers=bearer(ids["owner"]),
    ).status_code == 409
    assert client.patch(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['owner_membership']}",
        json={"role": "RESIDENT"},
        headers=bearer(ids["manager"]),
    ).status_code == 403
    assert client.post(
        f"/api/v1/organizations/{ids['organization_a']}/members/{ids['owner_membership']}/deactivate",
        headers=bearer(ids["manager"]),
    ).status_code == 403


def test_org_admin_changes_member_status_and_role_but_manager_cannot(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    with session_factory() as database:
        manager = database.get(User, ids["manager"])
        resident = database.get(User, ids["resident"])
        assert manager is not None and resident is not None
        organization = database.get(Organization, ids["organization_a"])
        assert organization is not None
        membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=resident.id,
            role=MembershipRole.RESIDENT,
        )
        database.add(membership)
        database.commit()
        membership_id = membership.id

    url = (
        f"/api/v1/organizations/{ids['organization_a']}"
        f"/members/{membership_id}"
    )
    assert client.patch(
        url, json={"role": "STAFF"}, headers=bearer(ids["manager"])
    ).status_code == 403
    assert client.post(f"{url}/deactivate", headers=bearer(ids["manager"])).status_code == 403
    role_response = client.patch(
        url, json={"role": "STAFF"}, headers=bearer(ids["owner"])
    )
    assert role_response.status_code == 200
    assert role_response.json()["role"] == "STAFF"
    deactivated = client.post(
        f"{url}/deactivate", headers=bearer(ids["owner"])
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["status"] == "INACTIVE"
    reactivated = client.post(
        f"{url}/reactivate", headers=bearer(ids["owner"])
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["status"] == "ACTIVE"


def test_manager_member_directory_reports_account_activity_for_staff_eligibility(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    with session_factory() as database:
        organization = database.get(Organization, ids["organization_a"])
        inactive_user = add_user(database, "inactive-staff@example.test", "Inactive Staff")
        inactive_user.is_active = False
        assert organization is not None
        database.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=inactive_user.id,
                role=MembershipRole.STAFF,
                status=MembershipStatus.ACTIVE,
            )
        )
        database.commit()
        inactive_user_id = inactive_user.id

    response = client.get(
        f"/api/v1/organizations/{ids['organization_a']}/members",
        headers=bearer(ids["manager"]),
    )
    assert response.status_code == 200
    inactive = next(member for member in response.json() if member["user_id"] == inactive_user_id)
    assert inactive["role"] == "STAFF"
    assert inactive["status"] == "ACTIVE"
    assert inactive["user_is_active"] is False
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}/members",
        headers=bearer(ids["resident"]),
    ).status_code == 404


def test_platform_admin_can_list_inspect_and_change_org_status_without_deleting(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    ids = seeded_roles(session_factory)
    list_url = "/api/v1/admin/organizations"
    assert client.get(list_url, headers=bearer(ids["manager"])).status_code == 403
    assert client.get(list_url, headers=bearer(ids["resident"])).status_code == 403
    assert client.get(list_url, headers=bearer(ids["staff"])).status_code == 403
    listing = client.get(list_url, headers=bearer(ids["admin"]))
    assert listing.status_code == 200
    assert listing.json()["total"] == 3
    assert listing.json()["items"][0]["member_count"] == 2  # manager + org admin
    assert client.patch(
        f"/api/v1/admin/organizations/{ids['organization_a']}/status",
        json={"is_active": False, "is_platform_admin": True},
        headers=bearer(ids["admin"]),
    ).status_code == 422
    org_url = f"/api/v1/admin/organizations/{ids['organization_a']}"
    assert client.get(org_url, headers=bearer(ids["admin"])).status_code == 200

    inactive = client.patch(
        f"{org_url}/status",
        json={"is_active": False},
        headers=bearer(ids["admin"]),
    )
    assert inactive.status_code == 200
    assert inactive.json()["is_active"] is False
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}",
        headers=bearer(ids["manager"]),
    ).status_code == 404
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}/settings",
        headers=bearer(ids["manager"]),
    ).status_code == 404
    assert client.get(
        f"/api/v1/organizations/{ids['organization_a']}/members",
        headers=bearer(ids["manager"]),
    ).status_code == 404
    assert client.get(org_url, headers=bearer(ids["admin"])).status_code == 200
    reactivated = client.patch(
        f"{org_url}/status",
        json={"is_active": True},
        headers=bearer(ids["admin"]),
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["is_active"] is True
    with session_factory() as database:
        assert database.get(Organization, ids["organization_a"]) is not None
        assert database.get(OrganizationMembership, ids["manager_membership"]) is not None


def test_platform_admin_can_recover_inactive_org_and_members_do_not_get_access(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as database:
        admin = add_user(
            database, "admin@example.test", "Platform Admin", platform_admin=True
        )
        member = add_user(database, "member@example.test", "Member")
        organization, _ = add_organization(
            database,
            "Offline Site",
            "offline-site",
            member,
            MembershipRole.MANAGER,
            active=False,
        )
        database.commit()
        admin_id = admin.id
        member_id = member.id
        org_id = organization.id

    assert client.get(
        f"/api/v1/organizations/{org_id}", headers=bearer(member_id)
    ).status_code == 404
    assert client.get(
        f"/api/v1/admin/organizations/{org_id}", headers=bearer(admin_id)
    ).status_code == 200


def test_unauthorized_organization_operations_return_401(client: TestClient) -> None:
    assert client.get("/api/v1/organizations/me").status_code == 401
    assert client.post(
        "/api/v1/organizations",
        json={"name": "No Auth", "organization_type": "RESIDENTIAL"},
    ).status_code == 401
    assert client.get("/api/v1/admin/organizations").status_code == 401
