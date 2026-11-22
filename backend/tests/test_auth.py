from datetime import UTC, datetime, timedelta
from typing import Iterator

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.dependencies import require_organization_role, require_platform_admin
from app.core.security import JWT_ALGORITHM, hash_password, verify_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import build_engine, get_db
from app.services.auth import (
    BootstrapConfigurationError,
    bootstrap_platform_admin,
)


JWT_TEST_SECRET = "test-only-secret-material-that-is-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'auth-tests.db'}")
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
    monkeypatch.setattr(settings, "jwt_secret_key", JWT_TEST_SECRET)

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    from app.main import app

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def registration_payload(
    email: str = "resident@example.com",
    role: str | None = None,
    organization_name: str = "North House",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "full_name": "Test Resident",
        "email": email,
        "password": "correct-horse-battery",
        "organization_name": organization_name,
        "organization_type": "HOSTEL",
    }
    if role is not None:
        payload["membership_role"] = role
    return payload


def register_and_login(
    client: TestClient,
    email: str = "resident@example.com",
    role: str | None = None,
) -> tuple[dict[str, object], str]:
    registration = client.post(
        "/api/v1/auth/register", json=registration_payload(email, role)
    )
    assert registration.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    return registration.json(), login.json()["access_token"]


def make_test_token(user_id: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        JWT_TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )


@pytest.mark.parametrize("role", [None, "ORGANIZATION_ADMIN"])
def test_registration_creates_user_and_requested_membership(
    client: TestClient,
    session_factory: sessionmaker[Session],
    role: str | None,
) -> None:
    """Creating a workspace always makes the registrant its Organization Admin."""
    response = client.post(
        "/api/v1/auth/register", json=registration_payload(role=role)
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "resident@example.com"
    # v2: the person who creates a workspace becomes its Owner (the legacy
    # ORGANIZATION_ADMIN request value is still accepted).
    assert body["organization"]["role"] == "OWNER"
    role = "OWNER"
    assert "password" not in body
    assert "password_hash" not in body
    with session_factory() as database:
        user = database.scalar(select(User))
        membership = database.scalar(select(OrganizationMembership))
        assert user is not None
        assert user.password_hash != "correct-horse-battery"
        assert verify_password(user.password_hash, "correct-horse-battery")
        assert not user.is_platform_admin
        assert membership is not None
        assert membership.role.value == role
        assert membership.status == MembershipStatus.ACTIVE


def test_registration_normalizes_email_and_names(client: TestClient) -> None:
    payload = registration_payload("  Resident@Example.COM  ")
    payload["full_name"] = "  Test Resident  "
    payload["organization_name"] = "  North House  "
    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    assert response.json()["email"] == "resident@example.com"
    assert response.json()["full_name"] == "Test Resident"


@pytest.mark.parametrize(
    "changes",
    [
        {"email": "not-an-email"},
        {"password": "DO_NOT_ECHO_" + ("p" * 130)},
        {"membership_role": "ADMIN"},
        {"membership_role": "MANAGER"},
        {"membership_role": "RESIDENT"},
    ],
)
def test_registration_rejects_invalid_email_password_or_admin_role(
    client: TestClient, changes: dict[str, str]
) -> None:
    payload = registration_payload()
    payload.update(changes)
    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422
    if "password" in changes:
        assert changes["password"] not in response.text


@pytest.mark.parametrize(
    "extra",
    [
        {"is_platform_admin": True},
        {"organization_id": 123},
        {"membership_status": "ACTIVE"},
        {"password_hash": "attacker-controlled"},
        {"is_admin": True},
    ],
)
def test_registration_forbids_privilege_and_existing_org_fields(
    client: TestClient, extra: dict[str, object]
) -> None:
    payload = registration_payload()
    payload.update(extra)

    assert client.post("/api/v1/auth/register", json=payload).status_code == 422


def test_duplicate_registration_and_slug_conflict_leave_no_partial_records(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    assert client.post(
        "/api/v1/auth/register", json=registration_payload()
    ).status_code == 201
    duplicate = registration_payload(
        "other@example.com", organization_name="North House"
    )
    assert client.post("/api/v1/auth/register", json=duplicate).status_code == 409
    duplicate_email = registration_payload(
        "RESIDENT@example.com", organization_name="South House"
    )
    assert client.post(
        "/api/v1/auth/register", json=duplicate_email
    ).status_code == 409

    with session_factory() as database:
        assert database.scalar(select(User.email)) == "resident@example.com"
        assert database.query(Organization).count() == 1
        assert database.query(OrganizationMembership).count() == 1


def test_login_uses_generic_invalid_credentials_and_hash_is_not_returned(
    client: TestClient,
) -> None:
    register_and_login(client)
    invalid_password = client.post(
        "/api/v1/auth/login",
        json={"email": "resident@example.com", "password": "wrong-password"},
    )
    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password"},
    )

    assert invalid_password.status_code == unknown_email.status_code == 401
    assert invalid_password.json() == unknown_email.json()
    assert "WWW-Authenticate" in invalid_password.headers
    assert "password_hash" not in invalid_password.text


def test_login_rejects_inactive_user(client: TestClient, session_factory) -> None:
    register_and_login(client)
    with session_factory() as database:
        user = database.scalar(select(User))
        assert user is not None
        user.is_active = False
        database.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "resident@example.com",
            "password": "correct-horse-battery",
        },
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_login_rejects_invalid_input(client: TestClient) -> None:
    assert client.post("/api/v1/auth/login", json={}).status_code == 422
    assert client.post(
        "/api/v1/auth/login",
        json={"email": "bad", "password": "anything"},
    ).status_code == 422


def test_login_token_claims_expiration_and_logout_contract(
    client: TestClient,
) -> None:
    _, token = register_and_login(client)
    claims = jwt.decode(
        token, JWT_TEST_SECRET, algorithms=[JWT_ALGORITHM]
    )
    assert set(claims) == {"sub", "iat", "exp", "v"}
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 200
    assert client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 204
    assert client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 401


@pytest.mark.parametrize(
    "token_kind", ["expired", "bad-signature", "malformed", "wrong-algorithm"]
)
def test_invalid_jwts_return_401_with_bearer_header(
    client: TestClient, token_kind: str
) -> None:
    now = datetime.now(UTC)
    claims = {
        "sub": "1",
        "iat": now - timedelta(minutes=10),
        "exp": now - timedelta(minutes=1),
    }
    if token_kind == "expired":
        token = jwt.encode(claims, JWT_TEST_SECRET, algorithm=JWT_ALGORITHM)
    elif token_kind == "bad-signature":
        token = jwt.encode(
            claims,
            "another-test-secret-with-enough-length-123",
            algorithm=JWT_ALGORITHM,
        )
    elif token_kind == "wrong-algorithm":
        token = jwt.encode(claims, JWT_TEST_SECRET, algorithm="HS384")
    else:
        token = "not.a.jwt"

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_me_returns_safe_profile_and_multiple_memberships(
    client: TestClient, session_factory
) -> None:
    registration, token = register_and_login(client)
    with session_factory() as database:
        user = database.scalar(select(User))
        assert user is not None
        second_org = Organization(
            name="Second House",
            slug="second-house",
            organization_type=OrganizationType.HOSTEL,
        )
        database.add(second_org)
        database.flush()
        database.add(
            OrganizationMembership(
                organization_id=second_org.id,
                user_id=user.id,
                role=MembershipRole.STAFF,
            )
        )
        database.commit()

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    profile = response.json()
    assert profile["id"] == registration["id"]
    assert profile["email"] == "resident@example.com"
    assert profile["is_active"] is True
    assert profile["is_platform_admin"] is False
    assert {
        membership["organization_name"] for membership in profile["memberships"]
    } == {"North House", "Second House"}
    assert "password_hash" not in response.text

    with session_factory() as database:
        user = database.scalar(select(User).where(User.email == "resident@example.com"))
        assert user is not None
        user.is_platform_admin = True
        database.commit()

    assert jwt.decode(token, JWT_TEST_SECRET, algorithms=[JWT_ALGORITHM])["sub"] == str(
        registration["id"]
    )
    promoted_token = make_test_token(registration["id"])
    promoted_profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {promoted_token}"},
    )
    assert promoted_profile.status_code == 200
    assert promoted_profile.json()["is_platform_admin"] is True
    assert "password_hash" not in promoted_profile.text


@pytest.mark.parametrize("auth_header", [None, "Basic abc", "Bearer invalid"])
def test_missing_or_malformed_authentication_is_401(
    client: TestClient, auth_header: str | None
) -> None:
    headers = {} if auth_header is None else {"Authorization": auth_header}
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("user_state", ["inactive", "deleted"])
def test_valid_token_rejected_for_inactive_or_deleted_user(
    client: TestClient, session_factory, user_state: str
) -> None:
    registration, token = register_and_login(client)
    with session_factory() as database:
        user = database.get(User, registration["id"])
        assert user is not None
        if user_state == "inactive":
            user.is_active = False
            database.commit()
        else:
            database.execute(
                delete(OrganizationMembership).where(
                    OrganizationMembership.user_id == user.id
                )
            )
            database.execute(delete(User).where(User.id == user.id))
            database.commit()

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_jwt_secret_is_required_to_issue_tokens(
    client: TestClient, monkeypatch
) -> None:
    client.post("/api/v1/auth/register", json=registration_payload())
    monkeypatch.setattr(settings, "jwt_secret_key", None)
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "resident@example.com",
            "password": "correct-horse-battery",
        },
    )

    assert response.status_code == 503
    assert "secret" not in response.text.lower()


def test_authorization_dependencies_scope_role_and_admin_checks(
    session_factory: sessionmaker[Session],
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", JWT_TEST_SECRET)
    with session_factory() as database:
        organization_a = Organization(
            name="A", slug="organization-a", organization_type=OrganizationType.HOSTEL
        )
        organization_b = Organization(
            name="B", slug="organization-b", organization_type=OrganizationType.HOSTEL
        )
        manager = User(
            email="manager@example.com",
            full_name="Manager",
            password_hash=hash_password("correct-horse-battery"),
        )
        platform_admin = User(
            email="platform@example.com",
            full_name="Platform Admin",
            password_hash=hash_password("correct-horse-battery"),
            is_platform_admin=True,
        )
        resident = User(
            email="resident@example.com",
            full_name="Resident",
            password_hash=hash_password("correct-horse-battery"),
        )
        database.add_all(
            [organization_a, organization_b, manager, platform_admin, resident]
        )
        database.flush()
        database.add(
            OrganizationMembership(
                organization_id=organization_a.id,
                user_id=manager.id,
                role=MembershipRole.MANAGER,
            )
        )
        database.add(
            OrganizationMembership(
                organization_id=organization_a.id,
                user_id=resident.id,
                role=MembershipRole.RESIDENT,
            )
        )
        database.commit()
        manager_id = manager.id
        admin_id = platform_admin.id
        resident_id = resident.id
        org_a_id = organization_a.id
        org_b_id = organization_b.id

    verification_app = FastAPI()

    @verification_app.get("/organizations/{organization_id}/manager")
    def manager_only(
        membership: OrganizationMembership = Depends(
            require_organization_role(MembershipRole.MANAGER)
        ),
    ) -> dict[str, int]:
        return {"organization_id": membership.organization_id}

    @verification_app.get("/platform/admin")
    def admin_only(
        user: User = Depends(require_platform_admin),
    ) -> dict[str, int]:
        return {"user_id": user.id}

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    verification_app.dependency_overrides[get_db] = override_get_db
    with TestClient(verification_app) as test_client:
        manager_token = make_test_token(manager_id)
        admin_token = make_test_token(admin_id)
        resident_token = make_test_token(resident_id)
        manager_headers = {"Authorization": f"Bearer {manager_token}"}
        admin_headers = {"Authorization": f"Bearer {admin_token}"}
        resident_headers = {"Authorization": f"Bearer {resident_token}"}
        assert test_client.get(
            f"/organizations/{org_a_id}/manager", headers=manager_headers
        ).status_code == 200
        assert test_client.get(
            f"/organizations/{org_b_id}/manager", headers=manager_headers
        ).status_code == 403
        assert test_client.get(
            f"/organizations/{org_a_id}/manager", headers=resident_headers
        ).status_code == 403
        assert test_client.get(
            "/platform/admin", headers=manager_headers
        ).status_code == 403
        assert test_client.get(
            f"/organizations/{org_a_id}/manager", headers=admin_headers
        ).status_code == 403
        assert test_client.get(
            "/platform/admin", headers=admin_headers
        ).status_code == 200
        assert test_client.get("/platform/admin").status_code == 401


@pytest.mark.parametrize("inactive_condition", ["membership", "organization"])
def test_inactive_membership_and_inactive_organization_are_denied(
    session_factory: sessionmaker[Session],
    monkeypatch,
    inactive_condition: str,
) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", JWT_TEST_SECRET)
    with session_factory() as database:
        organization = Organization(
            name="Inactive Org",
            slug="inactive-org",
            organization_type=OrganizationType.HOSTEL,
            is_active=inactive_condition != "organization",
        )
        user = User(
            email="member@example.com",
            full_name="Member",
            password_hash=hash_password("correct-horse-battery"),
        )
        database.add_all([organization, user])
        database.flush()
        membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=user.id,
            role=MembershipRole.MANAGER,
            status=(
                MembershipStatus.INACTIVE
                if inactive_condition == "membership"
                else MembershipStatus.ACTIVE
            ),
        )
        database.add(membership)
        database.commit()
        user_id = user.id
        organization_id = organization.id

    verification_app = FastAPI()

    @verification_app.get("/organizations/{organization_id}/manager")
    def manager_only(
        _membership: OrganizationMembership = Depends(
            require_organization_role(MembershipRole.MANAGER)
        ),
    ) -> dict[str, bool]:
        return {"ok": True}

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    verification_app.dependency_overrides[get_db] = override_get_db
    token = make_test_token(user_id)
    with TestClient(verification_app) as test_client:
        response = test_client.get(
            f"/organizations/{organization_id}/manager",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 403


def test_bootstrap_admin_is_hashed_idempotent_and_does_not_rotate_password(
    session_factory: sessionmaker[Session], monkeypatch
) -> None:
    monkeypatch.setattr(settings, "admin_email", "  admin@example.com ")
    monkeypatch.setattr(settings, "admin_password", "initial-admin-password")
    with session_factory() as database:
        admin, created = bootstrap_platform_admin(database)
        assert created is True
        original_hash = admin.password_hash
        assert admin.is_platform_admin
        assert verify_password(original_hash, "initial-admin-password")

        monkeypatch.setattr(settings, "admin_password", "rotated-admin-password")
        same_admin, created_again = bootstrap_platform_admin(database)
        assert same_admin.id == admin.id
        assert created_again is False
        assert same_admin.password_hash == original_hash
        assert not verify_password(same_admin.password_hash, "rotated-admin-password")
        assert database.query(User).count() == 1


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("admin@example.com", None),
        (None, "a-long-admin-password"),
        (None, None),
    ],
)
def test_bootstrap_admin_requires_complete_configuration(
    session_factory: sessionmaker[Session],
    monkeypatch,
    email: str | None,
    password: str | None,
) -> None:
    monkeypatch.setattr(settings, "admin_email", email)
    monkeypatch.setattr(settings, "admin_password", password)
    with session_factory() as database:
        with pytest.raises(BootstrapConfigurationError):
            bootstrap_platform_admin(database)
        assert database.query(User).count() == 0


def test_bootstrap_promotes_existing_user_without_changing_password(
    session_factory: sessionmaker[Session], monkeypatch
) -> None:
    monkeypatch.setattr(settings, "admin_email", "user@example.com")
    monkeypatch.setattr(settings, "admin_password", "new-admin-password")
    with session_factory() as database:
        user = User(
            email="user@example.com",
            full_name="Existing User",
            password_hash=hash_password("existing-user-password"),
        )
        database.add(user)
        database.commit()
        existing_hash = user.password_hash

        promoted, created = bootstrap_platform_admin(database)
        assert not created
        assert promoted.is_platform_admin
        assert promoted.password_hash == existing_hash
        assert verify_password(promoted.password_hash, "existing-user-password")


def test_bootstrap_rejects_short_password(
    session_factory: sessionmaker[Session], monkeypatch
) -> None:
    monkeypatch.setattr(settings, "admin_email", "admin@example.com")
    monkeypatch.setattr(settings, "admin_password", "short")
    with session_factory() as database:
        with pytest.raises(BootstrapConfigurationError):
            bootstrap_platform_admin(database)
        assert database.query(User).count() == 0
