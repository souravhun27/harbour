import re
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import InvitationStatus, MembershipRole, MembershipStatus, OrganizationType
from app.db.models import (
    AuditLog,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.services import invitations as invitation_service


SECRET = "invitation-api-tests-use-a-secret-with-32-bytes"
PASSWORD = "invited-user-password-123"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'invitation-tests.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)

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


def bearer(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": "Bearer " + token}


def add_user(database: Session, email: str, name: str) -> User:
    user = User(email=email, full_name=name, password_hash=hash_password(PASSWORD))
    database.add(user)
    database.flush()
    return user


def add_org(database, name, slug, user, role) -> tuple[Organization, OrganizationMembership]:
    organization = Organization(
        name=name, slug=slug, organization_type=OrganizationType.RESIDENTIAL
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


@pytest.fixture
def world(session_factory) -> dict[str, int]:
    with session_factory() as database:
        manager = add_user(database, "manager@example.test", "Manager")
        resident = add_user(database, "resident@example.test", "Resident")
        staff = add_user(database, "staff@example.test", "Staff")
        other_manager = add_user(database, "other@example.test", "Other Manager")
        org, manager_membership = add_org(database, "North", "north", manager, MembershipRole.MANAGER)
        database.add(
            OrganizationMembership(
                organization_id=org.id, user_id=resident.id,
                role=MembershipRole.RESIDENT, status=MembershipStatus.ACTIVE,
            )
        )
        database.add(
            OrganizationMembership(
                organization_id=org.id, user_id=staff.id,
                role=MembershipRole.STAFF, status=MembershipStatus.ACTIVE,
            )
        )
        other_org, _ = add_org(database, "South", "south", other_manager, MembershipRole.MANAGER)
        owner = add_user(database, "owner@example.test", "Owner")
        database.add(
            OrganizationMembership(
                organization_id=org.id, user_id=owner.id,
                role=MembershipRole.ORGANIZATION_ADMIN, status=MembershipStatus.ACTIVE,
            )
        )
        database.commit()
        return {
            "org": org.id,
            "other_org": other_org.id,
            "manager": manager.id,
            "owner": owner.id,
            "resident": resident.id,
            "staff": staff.id,
            "other_manager": other_manager.id,
            "manager_membership": manager_membership.id,
        }


def invite(client, world, email="new@example.test", role="RESIDENT", actor="manager", org="org"):
    return client.post(
        f"/api/v1/organizations/{world[org]}/invitations",
        json={"email": email, "role": role},
        headers=bearer(world[actor]),
    )


def token_of(response) -> str:
    return response.json()["invite_path"].rsplit("/", 1)[1]


def accept_new(client, token, name="New Person", password=PASSWORD):
    return client.post(
        "/api/v1/invitations/accept-new",
        json={"token": token, "full_name": name, "password": password},
    )


def test_manager_invites_resident_and_staff_with_dev_link(client, world, session_factory):
    resident = invite(client, world, "r@example.test", "RESIDENT")
    staff = invite(client, world, "s@example.test", "STAFF")
    assert resident.status_code == 201 and staff.status_code == 201
    body = resident.json()
    assert body["email_delivery"] == "NOT_CONFIGURED"
    assert body["invite_url"].endswith(body["invite_path"])
    assert body["invitation"]["status"] == "PENDING"
    token = token_of(resident)
    with session_factory() as database:
        row = database.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.email == "r@example.test")
        )
        assert row.organization_id == world["org"]
        assert row.token_hash == invitation_service.hash_token(token) != token
        assert database.scalar(
            select(func.count(AuditLog.id)).where(AuditLog.action == "INVITATION_CREATED")
        ) == 2


def test_invalid_input_and_manager_role_rejected(client, world):
    assert invite(client, world, "not-an-email").status_code == 422
    # Only organization admins may invite managers; a manager is forbidden.
    assert invite(client, world, role="MANAGER").status_code == 403
    assert invite(client, world, role="ADMIN").status_code == 422
    extra = client.post(
        f"/api/v1/organizations/{world['org']}/invitations",
        json={"email": "a@example.test", "role": "STAFF", "organization_id": 99},
        headers=bearer(world["manager"]),
    )
    assert extra.status_code == 422


def test_only_managers_of_the_organization_can_manage_invitations(client, world):
    assert invite(client, world, actor="resident").status_code == 403
    assert invite(client, world, actor="staff").status_code == 403
    assert invite(client, world, actor="other_manager").status_code == 404
    assert client.post(
        f"/api/v1/organizations/{world['org']}/invitations",
        json={"email": "a@example.test", "role": "STAFF"},
    ).status_code == 401
    created = invite(client, world)
    assert created.status_code == 201
    url = f"/api/v1/organizations/{world['org']}/invitations"
    assert client.get(url, headers=bearer(world["resident"])).status_code == 403
    assert client.get(url, headers=bearer(world["other_manager"])).status_code == 404
    other_url = f"/api/v1/organizations/{world['other_org']}/invitations/{created.json()['invitation']['id']}/revoke"
    assert client.post(other_url, headers=bearer(world["other_manager"])).status_code == 404


def test_duplicate_pending_and_existing_member_policy(client, world, session_factory):
    assert invite(client, world, "dup@example.test").status_code == 201
    assert invite(client, world, "DUP@example.test", "STAFF").status_code == 409
    assert invite(client, world, "resident@example.test").status_code == 409
    assert invite(client, world, "manager@example.test").status_code == 409
    with session_factory() as database:
        database.execute(
            update(OrganizationInvitation).values(expires_at=datetime.now(UTC) - timedelta(hours=1))
        )
        database.commit()
    assert invite(client, world, "dup@example.test").status_code == 201


def test_list_has_no_secrets_and_filters(client, world):
    first = invite(client, world, "a@example.test")
    invite(client, world, "b@example.test", "STAFF")
    token = token_of(first)
    url = f"/api/v1/organizations/{world['org']}/invitations"
    response = client.get(url, headers=bearer(world["manager"]))
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert token not in response.text
    assert "token" not in response.text
    assert client.get(url + "?search=b@", headers=bearer(world["manager"])).json()["total"] == 1
    assert client.get(url + "?status=ACCEPTED", headers=bearer(world["manager"])).json()["total"] == 0
    assert client.get(url + "?page_size=1", headers=bearer(world["manager"])).json()["items"].__len__() == 1


def test_validate_exposes_minimal_data(client, world):
    token = token_of(invite(client, world, "v@example.test", "STAFF"))
    ok = client.post("/api/v1/invitations/validate", json={"token": token})
    assert ok.status_code == 200
    assert ok.json() == {
        "status": "PENDING",
        "organization_name": "North",
        "role": "STAFF",
        "email": "v@example.test",
        "expires_at": ok.json()["expires_at"],
        "account_exists": False,
    }
    missing = client.post("/api/v1/invitations/validate", json={"token": "A" * 43})
    assert missing.status_code == 404
    assert client.post("/api/v1/invitations/validate", json={"token": "bad token!"}).status_code == 422


def test_new_user_accepts_and_joins_without_new_organization(client, world, session_factory):
    token = token_of(invite(client, world, "fresh@example.test", "STAFF"))
    with session_factory() as database:
        orgs_before = database.scalar(select(func.count(Organization.id)))
    response = accept_new(client, token, "Fresh Person")
    assert response.status_code == 201
    assert response.json()["role"] == "STAFF"
    assert response.json()["organization_id"] == world["org"]
    with session_factory() as database:
        assert database.scalar(select(func.count(Organization.id))) == orgs_before
        user = database.scalar(select(User).where(User.email == "fresh@example.test"))
        membership = database.scalar(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)
        )
        assert (membership.organization_id, membership.role) == (world["org"], MembershipRole.STAFF)
        assert database.scalar(
            select(func.count(AuditLog.id)).where(AuditLog.action == "INVITATION_ACCEPTED")
        ) == 1
    login = client.post(
        "/api/v1/auth/login", json={"email": "fresh@example.test", "password": PASSWORD}
    )
    assert login.status_code == 200
    # Replay is rejected and creates nothing.
    replay = accept_new(client, token, "Again")
    assert replay.status_code == 410
    with session_factory() as database:
        assert database.scalar(
            select(func.count(OrganizationMembership.id)).where(OrganizationMembership.user_id == user.id)
        ) == 1
    assert client.post("/api/v1/invitations/validate", json={"token": token}).json()["status"] == "ACCEPTED"


def test_new_user_path_rejected_when_account_exists(client, world):
    token = token_of(invite(client, world, "late@example.test"))
    response = accept_new(client, token)
    assert response.status_code == 201
    assert invite(client, world, "late@example.test").status_code == 409


def test_existing_user_accepts_with_matching_email_only(client, world, session_factory):
    with session_factory() as database:
        existing = add_user(database, "existing@example.test", "Existing")
        add_org(database, "Home", "home", existing, MembershipRole.RESIDENT)
        mismatch = add_user(database, "mismatch@example.test", "Mismatch")
        database.commit()
        existing_id, mismatch_id = existing.id, mismatch.id
    token = token_of(invite(client, world, "existing@example.test", "STAFF"))
    preview = client.post("/api/v1/invitations/validate", json={"token": token}).json()
    assert preview["account_exists"] is True
    assert accept_new(client, token).status_code == 409
    assert client.post("/api/v1/invitations/accept", json={"token": token}).status_code == 401
    wrong = client.post("/api/v1/invitations/accept", json={"token": token}, headers=bearer(mismatch_id))
    assert wrong.status_code == 403
    ok = client.post("/api/v1/invitations/accept", json={"token": token}, headers=bearer(existing_id))
    assert ok.status_code == 200
    assert ok.json()["role"] == "STAFF"
    again = client.post("/api/v1/invitations/accept", json={"token": token}, headers=bearer(existing_id))
    assert again.status_code == 410
    with session_factory() as database:
        rows = database.scalars(
            select(OrganizationMembership).where(OrganizationMembership.user_id == existing_id)
        ).all()
        assert len(rows) == 2
        assert database.scalar(select(func.count(User.id)).where(User.email == "existing@example.test")) == 1
    me = client.get("/api/v1/organizations/me", headers=bearer(existing_id))
    assert len({item["organization_id"] for item in me.json()}) == 2
    assert world["org"] in {item["organization_id"] for item in me.json()}


def test_payload_cannot_change_role_or_organization(client, world):
    token = token_of(invite(client, world, "p@example.test", "RESIDENT"))
    response = client.post(
        "/api/v1/invitations/accept-new",
        json={
            "token": token, "full_name": "P", "password": PASSWORD,
            "role": "MANAGER", "organization_id": world["other_org"],
        },
    )
    assert response.status_code == 422


def test_expired_and_revoked_invitations_rejected(client, world, session_factory):
    expired = token_of(invite(client, world, "e@example.test"))
    revoked_response = invite(client, world, "r2@example.test")
    revoked = token_of(revoked_response)
    revoke = client.post(
        f"/api/v1/organizations/{world['org']}/invitations/{revoked_response.json()['invitation']['id']}/revoke",
        headers=bearer(world["manager"]),
    )
    assert revoke.status_code == 200 and revoke.json()["status"] == "REVOKED"
    with session_factory() as database:
        database.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.email == "e@example.test")
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        database.commit()
    assert client.post("/api/v1/invitations/validate", json={"token": expired}).json() == {
        "status": "EXPIRED", "organization_name": None, "role": None,
        "email": None, "expires_at": None, "account_exists": None,
    }
    assert accept_new(client, expired).status_code == 410
    assert accept_new(client, revoked).status_code == 410
    assert client.post("/api/v1/invitations/validate", json={"token": revoked}).json()["status"] == "REVOKED"
    again = client.post(
        f"/api/v1/organizations/{world['org']}/invitations/{revoked_response.json()['invitation']['id']}/revoke",
        headers=bearer(world["manager"]),
    )
    assert again.status_code == 409
    listing = client.get(
        f"/api/v1/organizations/{world['org']}/invitations?status=EXPIRED",
        headers=bearer(world["manager"]),
    )
    assert listing.json()["total"] == 1


def test_resend_replaces_old_link(client, world):
    first = invite(client, world, "re@example.test")
    old_token = token_of(first)
    resent = client.post(
        f"/api/v1/organizations/{world['org']}/invitations/{first.json()['invitation']['id']}/resend",
        headers=bearer(world["manager"]),
    )
    assert resent.status_code == 201
    new_token = token_of(resent)
    assert new_token != old_token
    assert accept_new(client, old_token).status_code == 410
    assert accept_new(client, new_token).status_code == 201


def test_concurrent_acceptance_creates_one_membership(client, world, session_factory):
    token = token_of(invite(client, world, "race@example.test"))
    results: list[int] = []
    barrier = threading.Barrier(4)

    def worker() -> None:
        with session_factory() as database:
            barrier.wait()
            try:
                invitation_service.accept_as_new_user(database, token, "Racer", PASSWORD)
                results.append(201)
            except (
                invitation_service.InvitationUnavailable,
                invitation_service.InvitationConflict,
            ):
                results.append(409)
            except Exception:
                results.append(500)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(201) == 1
    assert 500 not in results
    with session_factory() as database:
        user_ids = database.scalars(select(User.id).where(User.email == "race@example.test")).all()
        assert len(user_ids) == 1
        assert database.scalar(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.user_id == user_ids[0]
            )
        ) == 1


def test_inactive_membership_cannot_reaccept_and_has_no_access(client, world, session_factory):
    token = token_of(invite(client, world, "gone@example.test"))
    accept_new(client, token)
    with session_factory() as database:
        user = database.scalar(select(User).where(User.email == "gone@example.test"))
        membership = database.scalar(
            select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)
        )
        user_id, membership_id = user.id, membership.id
    deactivate = client.post(
        f"/api/v1/organizations/{world['org']}/members/{membership_id}/deactivate",
        headers=bearer(world["owner"]),
    )
    assert deactivate.status_code == 200
    assert client.get(
        f"/api/v1/organizations/{world['org']}", headers=bearer(user_id)
    ).status_code == 404
    # A manager cannot re-invite an inactive member; reactivation is the path.
    assert invite(client, world, "gone@example.test").status_code == 409


def test_member_directory_filters_pagination_and_isolation(client, world):
    url = f"/api/v1/organizations/{world['org']}/members/directory"
    response = client.get(url, headers=bearer(world["manager"]))
    assert response.status_code == 200
    assert response.json()["total"] == 4  # manager, owner, resident, staff
    assert client.get(url + "?role=STAFF", headers=bearer(world["manager"])).json()["total"] == 1
    assert client.get(url + "?search=resid", headers=bearer(world["manager"])).json()["total"] == 1
    assert client.get(url + "?status=INACTIVE", headers=bearer(world["manager"])).json()["total"] == 0
    assert client.get(url + "?page_size=2&page=2", headers=bearer(world["manager"])).json()["items"].__len__() == 2
    assert client.get(url, headers=bearer(world["resident"])).status_code == 403
    assert client.get(url, headers=bearer(world["staff"])).status_code == 403
    assert client.get(url, headers=bearer(world["other_manager"])).status_code == 404
    assert "password" not in response.text


def test_membership_actions_audited_and_guarded(client, world, session_factory):
    with session_factory() as database:
        resident_membership = database.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.user_id == world["resident"]
            )
        )
    base = f"/api/v1/organizations/{world['org']}/members"
    # Managers run operations but cannot change roles or membership status.
    assert client.patch(
        f"{base}/{resident_membership}", json={"role": "STAFF"}, headers=bearer(world["manager"])
    ).status_code == 403
    assert client.post(f"{base}/{resident_membership}/deactivate", headers=bearer(world["manager"])).status_code == 403
    role = client.patch(
        f"{base}/{resident_membership}", json={"role": "STAFF"}, headers=bearer(world["owner"])
    )
    assert role.status_code == 200 and role.json()["role"] == "STAFF"
    assert client.post(f"{base}/{resident_membership}/deactivate", headers=bearer(world["owner"])).status_code == 200
    assert client.post(f"{base}/{resident_membership}/reactivate", headers=bearer(world["owner"])).status_code == 200
    last_manager = world["manager_membership"]
    assert client.post(f"{base}/{last_manager}/deactivate", headers=bearer(world["owner"])).status_code == 409
    assert client.patch(f"{base}/{last_manager}", json={"role": "STAFF"}, headers=bearer(world["owner"])).status_code == 409
    assert client.patch(
        f"{base}/{resident_membership}", json={"role": "STAFF"}, headers=bearer(world["staff"])
    ).status_code == 403
    assert client.patch(
        f"{base}/{resident_membership}", json={"role": "STAFF"}, headers=bearer(world["other_manager"])
    ).status_code == 404
    with session_factory() as database:
        actions = set(database.scalars(select(AuditLog.action)).all())
    assert {"MEMBERSHIP_ROLE_CHANGED", "MEMBERSHIP_DEACTIVATED", "MEMBERSHIP_ACTIVATED"} <= actions


def test_registration_still_creates_organization_and_login_works(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Owner", "email": "owner@example.test", "password": PASSWORD,
            "organization_name": "Fresh Org", "organization_type": "HOSTEL",
        },
    )
    assert response.status_code == 201
    assert client.post(
        "/api/v1/auth/login", json={"email": "owner@example.test", "password": PASSWORD}
    ).status_code == 200


def test_tokens_never_logged_or_stored_raw(client, world, session_factory, caplog):
    caplog.set_level("DEBUG")
    token = token_of(invite(client, world, "log@example.test"))
    accept_new(client, token)
    assert token not in caplog.text
    with session_factory() as database:
        dump = " ".join(
            str(value)
            for row in database.execute(select(OrganizationInvitation)).scalars()
            for value in (row.token_hash, row.email)
        ) + " ".join(str(d) for d in database.scalars(select(AuditLog.details)).all())
        assert token not in dump
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
