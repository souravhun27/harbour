"""Harbour v2 Stage 2: fixed default positions and organization templates."""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.authz import Action, authorize
from app.core.config import settings
from app.core.positions import (
    DEFAULT_POSITION_FOR_ROLE,
    ROLE_CEILING,
    TEMPLATES,
    Permission,
    default_template_key,
    position_for,
)
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import AuditLog, Organization, OrganizationMembership, User
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "v2-stage-two-tests-use-a-secret-with-at-least-32-bytes"
PASSWORD = "v2-stage-two-password"
O = "/api/v1/organizations"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'v2_stage2.db'}")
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
        org = Organization(name="Green Acres", slug="green-acres", organization_type=OrganizationType.RESIDENTIAL)
        database.add(org)
        database.flush()
        ids = {"org": org.id}
        people = {
            "owner": MembershipRole.OWNER,
            "coadmin": MembershipRole.ORGANIZATION_ADMIN,
            "manager": MembershipRole.MANAGER,
            "manager2": MembershipRole.MANAGER,
            "staff": MembershipRole.STAFF,
            "staff2": MembershipRole.STAFF,
            "resident": MembershipRole.RESIDENT,
        }
        for key, role in people.items():
            user = User(email=f"{key}@s2.test", full_name=f"Person {key}", password_hash=password, is_active=True)
            database.add(user)
            database.flush()
            ids[key] = user.id
            membership = OrganizationMembership(
                organization_id=org.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE
            )
            database.add(membership)
            database.flush()
            ids[f"{key}_m"] = membership.id
        database.commit()
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)}, SECRET, algorithm=JWT_ALGORITHM
    )
    return {"Authorization": f"Bearer {token}"}


def put_position(client, world, actor: str, target: str, key: str):
    return client.put(
        f"{O}/{world['org']}/members/{world[target + '_m']}/position",
        json={"position_key": key},
        headers=headers(world[actor]),
    )


# ------------------------------------------------------------------ catalog
def test_catalog_is_consistent_and_never_exceeds_base_role() -> None:
    assert {"residential", "hostel", "coliving", "office", "general"} <= set(TEMPLATES)
    for template in TEMPLATES.values():
        for role, key in DEFAULT_POSITION_FOR_ROLE.items():
            assert template.position(key).base_role == role
        for position in template.positions:
            assert position.permissions <= ROLE_CEILING[position.base_role]
    assert TEMPLATES["hostel"].position("warden").label == "Warden"
    assert TEMPLATES["office"].member_label == "Employee"
    assert default_template_key(OrganizationType.HOSTEL) == "hostel"
    assert default_template_key(OrganizationType.HOTEL) == "general"


def test_unknown_or_mismatched_position_falls_back_to_role_default() -> None:
    template = TEMPLATES["residential"]
    assert position_for(template, MembershipRole.STAFF, None).key == "technician"
    assert position_for(template, MembershipRole.STAFF, "warden").key == "technician"
    assert position_for(template, MembershipRole.RESIDENT, "society_manager").key == "member"
    assert position_for(template, MembershipRole.STAFF, "caretaker").key == "caretaker"


def test_public_catalog_endpoint(client, world) -> None:
    response = client.get("/api/v1/position-templates", headers=headers(world["resident"]))
    assert response.status_code == 200
    keys = [t["key"] for t in response.json()["templates"]]
    assert "residential" in keys and "office" in keys
    assert client.get("/api/v1/position-templates").status_code == 401


def test_access_context_exposes_position_permissions(session_factory, world) -> None:
    with session_factory() as database:
        staff = database.get(User, world["staff"])
        context = authorize(database, staff, world["org"], Action.VIEW_ORGANIZATION)
        assert Permission.REQUESTS_WORK in context.permissions
        assert Permission.REQUESTS_ASSIGN not in context.permissions


# ------------------------------------------------------------------ viewing
def test_positions_overview_counts_and_access(client, world) -> None:
    response = client.get(f"{O}/{world['org']}/positions", headers=headers(world["manager"]))
    assert response.status_code == 200
    data = response.json()
    assert data["template"]["key"] == "residential" and data["template"]["is_default"] is True
    counts = {p["key"]: p["member_count"] for p in data["positions"]}
    assert counts["manager"] == 2 and counts["technician"] == 2 and counts["member"] == 1 and counts["owner"] == 1
    assert "Plumbing" in data["template"]["default_teams"]
    for actor in ("staff", "resident"):
        assert client.get(f"{O}/{world['org']}/positions", headers=headers(world[actor])).status_code == 403


def test_member_lists_show_positions(client, world) -> None:
    members = client.get(f"{O}/{world['org']}/members", headers=headers(world["manager"])).json()
    labels = {m["email"]: m["position_label"] for m in members}
    assert labels["owner@s2.test"] == "Owner" and labels["staff@s2.test"] == "Technician"
    assert labels["resident@s2.test"] == "Resident"
    mine = client.get(f"{O}/me", headers=headers(world["resident"])).json()[0]
    assert mine["position_label"] == "Resident" and mine["member_label"] == "Resident"


# ------------------------------------------------------------------ assigning
def test_manager_can_set_staff_positions_and_change_is_logged(client, world, session_factory) -> None:
    response = put_position(client, world, "manager", "staff", "caretaker")
    assert response.status_code == 200, response.text
    assert response.json()["position_label"] == "Caretaker" and response.json()["role"] == "STAFF"
    with session_factory() as database:
        log = database.scalar(select(AuditLog).where(AuditLog.action == "POSITION_CHANGED"))
        assert log is not None and log.details == {"from": "technician", "to": "caretaker"}


def test_managers_cannot_change_levels_or_manager_positions(client, world) -> None:
    assert put_position(client, world, "manager", "staff", "society_manager").status_code == 403
    assert put_position(client, world, "manager", "resident", "technician").status_code == 403
    assert put_position(client, world, "manager", "manager2", "society_manager").status_code == 403
    for actor in ("staff", "resident"):
        assert put_position(client, world, actor, "staff2", "caretaker").status_code == 403


def test_admins_can_change_levels_through_positions(client, world, session_factory) -> None:
    response = put_position(client, world, "coadmin", "staff", "society_manager")
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "MANAGER" and response.json()["position_key"] == "society_manager"
    back = put_position(client, world, "owner", "staff", "security_guard")
    assert back.status_code == 200 and back.json()["role"] == "STAFF"


def test_last_manager_is_kept(client, world) -> None:
    assert put_position(client, world, "owner", "manager2", "technician").status_code == 200
    blocked = put_position(client, world, "owner", "manager", "technician")
    assert blocked.status_code == 409


def test_position_guards(client, world) -> None:
    assert put_position(client, world, "owner", "staff", "warden").status_code == 422  # not in this template
    assert put_position(client, world, "owner", "staff", "co_admin").status_code == 409  # seat, not position
    assert put_position(client, world, "owner", "coadmin", "manager").status_code == 409  # co-admin tools only
    assert put_position(client, world, "manager", "manager", "society_manager").status_code == 403  # own position
    missing = client.put(f"{O}/{world['org']}/members/99999/position", json={"position_key": "caretaker"}, headers=headers(world["owner"]))
    assert missing.status_code == 404


def test_role_change_resets_position_to_default(client, world, session_factory) -> None:
    put_position(client, world, "manager", "staff", "caretaker")
    promoted = client.patch(
        f"{O}/{world['org']}/members/{world['staff_m']}", json={"role": "MANAGER"}, headers=headers(world["owner"])
    )
    assert promoted.status_code == 200
    assert promoted.json()["position_key"] == "manager"
    with session_factory() as database:
        assert database.get(OrganizationMembership, world["staff_m"]).position_key is None


# ------------------------------------------------------------------ templates
def test_template_switch_resets_missing_positions(client, world, session_factory) -> None:
    put_position(client, world, "manager", "staff", "caretaker")
    put_position(client, world, "manager", "staff2", "security_guard")
    assert client.put(f"{O}/{world['org']}/template", json={"template_key": "office"}, headers=headers(world["manager"])).status_code == 403
    switched = client.put(f"{O}/{world['org']}/template", json={"template_key": "hostel"}, headers=headers(world["coadmin"]))
    assert switched.status_code == 200, switched.text
    assert switched.json()["template"]["key"] == "hostel"
    with session_factory() as database:
        assert database.get(OrganizationMembership, world["staff_m"]).position_key == "caretaker"  # exists in hostel
        assert database.get(OrganizationMembership, world["staff2_m"]).position_key == "technician"  # guard doesn't
        assert database.scalar(select(AuditLog).where(AuditLog.action == "TEMPLATE_CHANGED")) is not None
    members = client.get(f"{O}/{world['org']}/members", headers=headers(world["owner"])).json()
    assert {m["email"]: m["position_label"] for m in members}["resident@s2.test"] == "Student"
    assert client.put(f"{O}/{world['org']}/template", json={"template_key": "spaceship"}, headers=headers(world["owner"])).status_code == 422


# ------------------------------------------------------------------ invitations
def test_invitation_with_position_is_applied_on_accept(client, world, session_factory) -> None:
    created = client.post(
        f"{O}/{world['org']}/invitations",
        json={"email": "newguard@s2.test", "role": "STAFF", "position_key": "security_guard"},
        headers=headers(world["manager"]),
    )
    assert created.status_code == 201, created.text
    assert created.json()["invitation"]["position_label"] == "Security guard"
    token = created.json()["invite_path"].rsplit("/", 1)[-1]
    accepted = client.post(
        "/api/v1/invitations/accept-new",
        json={"token": token, "full_name": "New Guard", "password": "a-long-enough-password"},
    )
    assert accepted.status_code in {200, 201}, accepted.text
    with session_factory() as database:
        membership = database.scalar(
            select(OrganizationMembership).join(User).where(User.email == "newguard@s2.test")
        )
        assert membership.role == MembershipRole.STAFF and membership.position_key == "security_guard"


def test_invitation_position_must_match_role_and_inviter(client, world) -> None:
    url = f"{O}/{world['org']}/invitations"
    mismatch = client.post(url, json={"email": "x@s2.test", "role": "RESIDENT", "position_key": "caretaker"}, headers=headers(world["manager"]))
    assert mismatch.status_code == 403
    seat = client.post(url, json={"email": "y@s2.test", "role": "ORGANIZATION_ADMIN", "position_key": "co_admin"}, headers=headers(world["owner"]))
    assert seat.status_code == 403
    unknown = client.post(url, json={"email": "z@s2.test", "role": "STAFF", "position_key": "warden"}, headers=headers(world["manager"]))
    assert unknown.status_code == 403
    plain = client.post(url, json={"email": "w@s2.test", "role": "STAFF"}, headers=headers(world["manager"]))
    assert plain.status_code == 201 and plain.json()["invitation"]["position_label"] == "Technician"


# ------------------------------------------------------------------ migration
def test_migration_backfills_templates_and_positions(tmp_path) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'stage2_migration.db'}"
    config = Config(str(backend / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "b7e2c4d1a9f3")
    engine = build_engine(url)
    with engine.begin() as connection:
        connection.execute(text("insert into users(id,email,full_name,password_hash,is_active,is_platform_admin) values (1,'a@m.test','A','x',1,0),(2,'b@m.test','B','x',1,0)"))
        connection.execute(text(
            "insert into organizations(id,name,slug,organization_type,is_active,settings) values "
            "(1,'H','h','HOSTEL',1,'{}'),(2,'Z','z','HOTEL',1,'{}')"
        ))
        connection.execute(text(
            "insert into organization_memberships(id,organization_id,user_id,role,status,created_at) values "
            "(1,1,1,'OWNER','ACTIVE','2026-01-01'),(2,1,2,'STAFF','ACTIVE','2026-01-02')"
        ))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert dict(connection.execute(text("select id, template_key from organizations")).all()) == {1: "hostel", 2: "general"}
        assert dict(connection.execute(text("select id, position_key from organization_memberships")).all()) == {1: "owner", 2: "technician"}
    command.downgrade(config, "b7e2c4d1a9f3")
    with engine.connect() as connection:
        columns = [row[1] for row in connection.execute(text("pragma table_info(organization_memberships)")).all()]
    assert "position_key" not in columns
    engine.dispose()
