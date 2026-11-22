"""Harbour v2 Stage 1: owner role, owner-only powers, HQ privacy wall, support access.

Every rule in the Stage 1 plan has at least one test here. All permission
decisions under test come from the single ``app.core.authz.authorize`` function.
"""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core import authz
from app.core.authz import Action, AuthorizationForbidden, AuthorizationNotFound, authorize
from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import (
    AuditLog,
    Organization,
    OrganizationMembership,
    SupportAccessEvent,
    SupportAccessGrant,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.services.owner import finalize_due_deletions

SECRET = "v2-stage-one-tests-use-a-secret-with-at-least-32-bytes"
PASSWORD = "v2-stage-one-password"
P = "/api/v1/platform"
O = "/api/v1/organizations"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'v2_stage1.db'}")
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
        password = hash_password(PASSWORD)
        org = Organization(name="Lotus Towers", slug="lotus-towers", organization_type=OrganizationType.RESIDENTIAL)
        other = Organization(name="Other Place", slug="other-place", organization_type=OrganizationType.HOSTEL)
        database.add_all([org, other])
        database.flush()
        ids = {"org": org.id, "other": other.id}
        people = {
            "owner": (org, MembershipRole.OWNER),
            "coadmin": (org, MembershipRole.ORGANIZATION_ADMIN),
            "coadmin2": (org, MembershipRole.ORGANIZATION_ADMIN),
            "manager": (org, MembershipRole.MANAGER),
            "staff": (org, MembershipRole.STAFF),
            "resident": (org, MembershipRole.RESIDENT),
            "other_owner": (other, MembershipRole.OWNER),
        }
        for key, (organization, role) in people.items():
            user = User(email=f"{key}@v2.test", full_name=f"Person {key}", password_hash=password, is_active=True)
            database.add(user)
            database.flush()
            ids[key] = user.id
            membership = OrganizationMembership(
                organization_id=organization.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE
            )
            database.add(membership)
            database.flush()
            ids[f"{key}_m"] = membership.id
        hq = User(
            email="hq@harbour.test", full_name="HQ Person", password_hash=password, is_active=True, is_platform_admin=True
        )
        database.add(hq)
        database.commit()
        ids["hq"] = hq.id
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)}, SECRET, algorithm=JWT_ALGORITHM
    )
    return {"Authorization": f"Bearer {token}"}


def set_backup(client: TestClient, world, membership_key: str = "coadmin") -> None:
    response = client.put(
        f"{O}/{world['org']}/backup-owner",
        json={"membership_id": world[f"{membership_key}_m"]},
        headers=headers(world["owner"]),
    )
    assert response.status_code == 200, response.text


# ------------------------------------------------------------------ central policy
def test_policy_table_nests_owner_over_coadmin_over_manager() -> None:
    for action in Action:
        if action in authz.HQ_ACTIONS:
            assert action not in authz.ROLE_POLICY
            continue
        allowed = authz.ROLE_POLICY[action]
        if MembershipRole.MANAGER in allowed:
            assert MembershipRole.ORGANIZATION_ADMIN in allowed, action
        if MembershipRole.ORGANIZATION_ADMIN in allowed:
            assert MembershipRole.OWNER in allowed, action
    owner_only = {
        Action.BILLING, Action.EXPORT_WORKSPACE, Action.DELETE_WORKSPACE,
        Action.TRANSFER_OWNERSHIP, Action.MANAGE_BACKUP_OWNER, Action.GRANT_SUPPORT_ACCESS,
    }
    for action in owner_only:
        assert authz.ROLE_POLICY[action] == frozenset({MembershipRole.OWNER}), action


def test_authorize_hides_other_orgs_and_gives_hq_no_tenant_access(session_factory, world) -> None:
    with session_factory() as database:
        owner = database.get(User, world["owner"])
        hq = database.get(User, world["hq"])
        resident = database.get(User, world["resident"])
        assert authorize(database, owner, world["org"], Action.BILLING).role == MembershipRole.OWNER
        with pytest.raises(AuthorizationNotFound):
            authorize(database, owner, world["other"], Action.VIEW_ORGANIZATION)
        with pytest.raises(AuthorizationNotFound):
            authorize(database, hq, world["org"], Action.VIEW_ORGANIZATION)
        with pytest.raises(AuthorizationForbidden):
            authorize(database, resident, world["org"], Action.MANAGE_OPERATIONS)
        with pytest.raises(AuthorizationForbidden):
            authorize(database, owner, None, Action.HQ_CONSOLE)
        assert authorize(database, hq, None, Action.HQ_CONSOLE).user.id == hq.id


# ------------------------------------------------------------------ owner role
def test_only_one_owner_per_organization(session_factory, world) -> None:
    with session_factory() as database:
        membership = database.get(OrganizationMembership, world["coadmin_m"])
        membership.role = MembershipRole.OWNER
        with pytest.raises(IntegrityError):
            database.commit()


def test_registration_makes_the_creator_owner(client) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Anita Desai",
            "email": "anita@v2.test",
            "password": "a-long-enough-password",
            "organization_name": "Anita Homes",
            "organization_type": "RESIDENTIAL",
        },
    )
    assert response.status_code in {200, 201}, response.text
    assert response.json()["organization"]["role"] == "OWNER"


def test_owner_cannot_be_demoted_deactivated_or_removed(client, world) -> None:
    for actor in ("owner", "coadmin"):
        h = headers(world[actor])
        member = f"{O}/{world['org']}/members/{world['owner_m']}"
        assert client.patch(member, json={"role": "MANAGER"}, headers=h).status_code in {403, 409}
        assert client.post(f"{member}/deactivate", headers=h).status_code in {403, 409}
        removed = client.delete(
            f"{P}/organizations/{world['org']}/admins/{world['owner_m']}?confirm=true", headers=h
        )
        assert removed.status_code == 409
    # Nobody can be promoted into the owner seat through a role change.
    promote = client.patch(
        f"{O}/{world['org']}/members/{world['coadmin_m']}", json={"role": "OWNER"}, headers=headers(world["owner"])
    )
    assert promote.status_code in {403, 422}


def test_owner_only_actions_are_refused_to_coadmins_and_managers(client, world) -> None:
    org = world["org"]
    calls = [
        ("get", f"{O}/{org}/owner", None),
        ("get", f"{O}/{org}/billing", None),
        ("patch", f"{O}/{org}/billing", {"billing_contact_email": "bills@v2.test"}),
        ("get", f"{O}/{org}/export", None),
        ("post", f"{O}/{org}/deletion", {"confirm_name": "Lotus Towers", "password": PASSWORD}),
        ("post", f"{O}/{org}/ownership/transfer", {"membership_id": world["coadmin_m"], "password": PASSWORD}),
        ("put", f"{O}/{org}/backup-owner", {"membership_id": world["coadmin_m"]}),
        ("post", f"{O}/{org}/support-access", {"hours": 24, "reason": "Help please"}),
    ]
    for actor in ("coadmin", "manager", "staff", "resident"):
        for method, url, body in calls:
            kwargs = {"headers": headers(world[actor])}
            if body is not None:
                kwargs["json"] = body
            assert getattr(client, method)(url, **kwargs).status_code == 403, (actor, method, url)
    # Owners of another workspace and HQ are not even told it exists.
    for actor in ("other_owner", "hq"):
        assert client.get(f"{O}/{org}/billing", headers=headers(world[actor])).status_code == 404


def test_billing_placeholder_is_owner_only_and_editable(client, world) -> None:
    h = headers(world["owner"])
    billing = client.get(f"{O}/{world['org']}/billing", headers=h).json()
    assert billing["plan"] == "TRIAL" and billing["payments_enabled"] is False
    updated = client.patch(f"{O}/{world['org']}/billing", json={"billing_contact_email": "Bills@V2.test"}, headers=h)
    assert updated.status_code == 200 and updated.json()["billing_contact_email"] == "bills@v2.test"
    assert client.patch(
        f"{O}/{world['org']}/billing", json={"billing_contact_email": "nope"}, headers=h
    ).status_code == 422


# ------------------------------------------------------------------ backup owner
def test_backup_owner_must_be_an_active_coadmin_and_warning_shows_until_set(client, world) -> None:
    h = headers(world["owner"])
    overview = client.get(f"{O}/{world['org']}/owner", headers=h).json()
    assert overview["backup_owner"] is None and overview["warnings"]
    bad = client.put(f"{O}/{world['org']}/backup-owner", json={"membership_id": world["manager_m"]}, headers=h)
    assert bad.status_code == 409
    set_backup(client, world)
    overview = client.get(f"{O}/{world['org']}/owner", headers=h).json()
    assert overview["backup_owner"]["membership_id"] == world["coadmin_m"] and overview["warnings"] == []
    # Switching the backup moves the single flag.
    set_backup(client, world, "coadmin2")
    overview = client.get(f"{O}/{world['org']}/owner", headers=h).json()
    assert overview["backup_owner"]["membership_id"] == world["coadmin2_m"]
    cleared = client.delete(f"{O}/{world['org']}/backup-owner", headers=h).json()
    assert cleared["backup_owner"] is None


def test_demoting_the_backup_owner_clears_the_flag(client, world, session_factory) -> None:
    set_backup(client, world)
    demote = client.patch(
        f"{O}/{world['org']}/members/{world['coadmin_m']}", json={"role": "MANAGER"}, headers=headers(world["owner"])
    )
    assert demote.status_code == 200, demote.text
    with session_factory() as database:
        assert database.get(OrganizationMembership, world["coadmin_m"]).is_backup_owner is False


# ------------------------------------------------------------------ transfer
def test_transfer_needs_backup_password_and_coadmin_target(client, world, session_factory) -> None:
    h = headers(world["owner"])
    url = f"{O}/{world['org']}/ownership/transfer"
    no_backup = client.post(url, json={"membership_id": world["coadmin_m"], "password": PASSWORD}, headers=h)
    assert no_backup.status_code == 409
    set_backup(client, world, "coadmin2")
    assert client.post(url, json={"membership_id": world["coadmin_m"], "password": "wrong"}, headers=h).status_code == 403
    assert client.post(url, json={"membership_id": world["manager_m"], "password": PASSWORD}, headers=h).status_code == 409
    done = client.post(url, json={"membership_id": world["coadmin_m"], "password": PASSWORD}, headers=h)
    assert done.status_code == 200, done.text
    with session_factory() as database:
        assert database.get(OrganizationMembership, world["coadmin_m"]).role == MembershipRole.OWNER
        assert database.get(OrganizationMembership, world["owner_m"]).role == MembershipRole.ORGANIZATION_ADMIN
        owners = database.scalars(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == world["org"],
                OrganizationMembership.role == MembershipRole.OWNER,
            )
        ).all()
        assert len(owners) == 1
        assert database.scalar(select(AuditLog).where(AuditLog.action == "OWNERSHIP_TRANSFERRED")) is not None
    # The previous owner lost owner powers; the new owner has them.
    assert client.get(f"{O}/{world['org']}/billing", headers=h).status_code == 403
    assert client.get(f"{O}/{world['org']}/billing", headers=headers(world["coadmin"])).status_code == 200


# ------------------------------------------------------------------ export / delete
def test_export_contains_workspace_data_without_secrets(client, world) -> None:
    response = client.get(f"{O}/{world['org']}/export", headers=headers(world["owner"]))
    assert response.status_code == 200
    data = response.json()
    assert data["organization"]["name"] == "Lotus Towers"
    assert len(data["tables"]["organization_memberships"]) == 6
    assert "password_hash" not in response.text
    assert "other_owner@v2.test" not in response.text


def test_deletion_is_a_cancellable_30_day_soft_delete(client, world, session_factory) -> None:
    h = headers(world["owner"])
    url = f"{O}/{world['org']}/deletion"
    body = {"confirm_name": "Lotus Towers", "password": PASSWORD}
    assert client.post(url, json=body, headers=h).status_code == 409  # no backup owner yet
    set_backup(client, world)
    assert client.post(url, json={**body, "confirm_name": "lotus"}, headers=h).status_code == 422
    assert client.post(url, json={**body, "password": "bad"}, headers=h).status_code == 403
    requested = client.post(url, json=body, headers=h)
    assert requested.status_code == 200 and requested.json()["grace_days"] == 30
    # Members lose access; the owner can still export or cancel.
    assert client.get(f"{O}/{world['org']}", headers=headers(world["manager"])).status_code == 404
    assert client.get(f"{O}/{world['org']}/export", headers=h).status_code == 200
    assert client.get(f"{O}/{world['org']}/billing", headers=h).status_code == 404
    assert client.delete(url, headers=h).status_code == 200
    assert client.get(f"{O}/{world['org']}", headers=headers(world["manager"])).status_code == 200
    # After the grace period the workspace is gone for everyone.
    client.post(url, json=body, headers=h)
    with session_factory() as database:
        organization = database.get(Organization, world["org"])
        organization.deletion_requested_at = datetime.now(UTC) - timedelta(days=31)
        database.commit()
    assert client.get(f"{O}/{world['org']}/export", headers=h).status_code == 404
    with session_factory() as database:
        assert finalize_due_deletions(database) == 1
        assert database.get(Organization, world["org"]).deleted_at is not None


# ------------------------------------------------------------------ HQ wall
def test_hq_console_is_metadata_only(client, world) -> None:
    h = headers(world["hq"])
    listing = client.get(f"{P}/organizations", headers=h)
    assert listing.status_code == 200
    assert "@v2.test" not in listing.text and "Person " not in listing.text
    detail = client.get(f"{P}/organizations/{world['org']}", headers=h)
    assert detail.status_code == 200
    assert "@v2.test" not in detail.text and "Person " not in detail.text
    assert detail.json()["has_owner"] is True
    assert detail.json()["support_access"] == {"active": False, "expires_at": None}
    for path in ("/users", "/admins", "/invitations", f"/users/{world['resident']}"):
        assert client.get(P + path, headers=h).status_code == 404
    # Tenant endpoints and org-admin tools are closed to HQ.
    assert client.get(f"{O}/{world['org']}", headers=h).status_code == 404
    assert client.get(f"{O}/{world['org']}/members", headers=h).status_code == 404
    assert client.get(f"{P}/organizations/{world['org']}/admins", headers=h).status_code == 404
    assert client.get(f"{O}/{world['org']}/admin-center/overview", headers=h).status_code == 403
    assert client.get(f"{O}/{world['org']}/support-access", headers=h).status_code == 404


def test_hq_invites_an_owner_not_a_picked_user(client, world) -> None:
    h = headers(world["hq"])
    created = client.post(
        f"{P}/organizations",
        json={"name": "Fresh Place", "organization_type": "HOSTEL", "admin_invite_email": "boss@fresh.test"},
        headers=h,
    )
    assert created.status_code == 200, created.text
    assert created.json()["invitation"]["role"] == "OWNER"
    picked = client.post(
        f"{P}/organizations",
        json={"name": "Picked Place", "organization_type": "HOSTEL", "admin_user_id": world["resident"]},
        headers=h,
    )
    assert picked.status_code in {400, 422}


def test_coadmin_tools_stay_inside_the_workspace(client, world) -> None:
    h = headers(world["coadmin"])
    eligible = client.get(f"{P}/organizations/{world['org']}/eligible-users", headers=h)
    assert eligible.status_code == 200
    assert "other_owner@v2.test" not in eligible.text
    admins = client.get(f"{P}/organizations/{world['org']}/admins", headers=h).json()
    assert sum(1 for a in admins["administrators"] if a["is_owner"]) == 1
    assert client.get(f"{P}/organizations/{world['org']}/admins", headers=headers(world["manager"])).status_code == 403


# ------------------------------------------------------------------ support access
def test_support_access_lifecycle_and_log(client, world, session_factory) -> None:
    org = world["org"]
    hq = headers(world["hq"])
    owner = headers(world["owner"])
    view = f"{P}/organizations/{org}/support/overview"
    assert client.get(view, headers=hq).status_code == 403  # no grant yet
    assert client.post(f"{O}/{org}/support-access", json={"hours": 73, "reason": "too long"}, headers=owner).status_code == 422
    grant = client.post(f"{O}/{org}/support-access", json={"hours": 2, "reason": "Login trouble"}, headers=owner)
    assert grant.status_code == 201 and grant.json()["active"] is True
    seen = client.get(view, headers=hq)
    assert seen.status_code == 200
    assert {m["role"] for m in seen.json()["members"]} >= {"OWNER", "RESIDENT"}
    # Writes are always refused and still logged.
    assert client.post(f"{P}/organizations/{org}/support/members", json={}, headers=hq).status_code == 403
    assert client.delete(f"{P}/organizations/{org}/support/anything", headers=hq).status_code == 403
    # Non-HQ users can't use the support views even with a grant open.
    assert client.get(view, headers=owner).status_code == 403
    log = client.get(f"{O}/{org}/support-access", headers=headers(world["coadmin"]))
    assert log.status_code == 200
    statuses = sorted(e["status_code"] for e in log.json()["events"])
    assert statuses == [200, 403, 403]
    assert client.get(f"{O}/{org}/support-access", headers=headers(world["manager"])).status_code == 403
    # Revoking closes access immediately.
    assert client.delete(f"{O}/{org}/support-access/{grant.json()['id']}", headers=owner).status_code == 200
    assert client.get(view, headers=hq).status_code == 403
    with session_factory() as database:
        assert database.scalar(select(AuditLog).where(AuditLog.action == "SUPPORT_ACCESS_REVOKED")) is not None


def test_support_grant_expires_and_is_per_organization(client, world, session_factory) -> None:
    owner = headers(world["owner"])
    grant = client.post(
        f"{O}/{world['org']}/support-access", json={"reason": "Data question"}, headers=owner
    ).json()
    assert grant["active"] is True
    hq = headers(world["hq"])
    assert client.get(f"{P}/organizations/{world['other']}/support/overview", headers=hq).status_code == 403
    with session_factory() as database:
        row = database.get(SupportAccessGrant, grant["id"])
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        database.commit()
    assert client.get(f"{P}/organizations/{world['org']}/support/overview", headers=hq).status_code == 403
    with session_factory() as database:
        assert database.scalar(select(SupportAccessEvent)) is None


def test_only_one_support_grant_is_open_at_a_time(client, world) -> None:
    owner = headers(world["owner"])
    url = f"{O}/{world['org']}/support-access"
    client.post(url, json={"reason": "first"}, headers=owner)
    client.post(url, json={"reason": "second"}, headers=owner)
    state = client.get(url, headers=owner).json()
    assert sum(1 for g in state["grants"] if g["active"]) == 1
    assert state["active_grant"]["reason"] == "second"


# ------------------------------------------------------------------ migration
def test_migration_promotes_one_owner_per_existing_organization(tmp_path) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'stage1_migration.db'}"
    config = Config(str(backend / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "f1a2b3c4d5e7")
    engine = build_engine(url)
    with engine.begin() as connection:
        for i in range(1, 6):
            connection.execute(
                text("insert into users(id,email,full_name,password_hash,is_active,is_platform_admin) "
                     "values (:i,:e,'U','x',1,0)"),
                {"i": i, "e": f"u{i}@m.test"},
            )
        connection.execute(text(
            "insert into organizations(id,name,slug,organization_type,is_active,settings) values "
            "(1,'A','a','RESIDENTIAL',1,'{}'),(2,'B','b','HOSTEL',1,'{}')"
        ))
        connection.execute(text(
            "insert into organization_memberships(id,organization_id,user_id,role,status,created_at) values "
            "(1,1,1,'MANAGER','ACTIVE','2026-01-01'),(2,1,2,'ORGANIZATION_ADMIN','ACTIVE','2026-01-02'),"
            "(3,1,3,'ORGANIZATION_ADMIN','ACTIVE','2026-01-03'),(4,2,4,'MANAGER','ACTIVE','2026-01-01'),"
            "(5,2,5,'RESIDENT','ACTIVE','2026-01-01')"
        ))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        roles = dict(connection.execute(text("select id, role from organization_memberships")).all())
    # Earliest admin owns org 1, the other admin becomes a co-admin; an org with
    # no admin is owned by its earliest manager.
    assert roles == {1: "MANAGER", 2: "OWNER", 3: "ORGANIZATION_ADMIN", 4: "OWNER", 5: "RESIDENT"}
    command.downgrade(config, "f1a2b3c4d5e7")
    with engine.connect() as connection:
        roles = dict(connection.execute(text("select id, role from organization_memberships")).all())
    assert "OWNER" not in roles.values()
    engine.dispose()
