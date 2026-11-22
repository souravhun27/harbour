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
from app.db.models import (
    DashboardLayout,
    Notification,
    Organization,
    OrganizationMembership,
    PlatformAuditLog,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "phase-fifteen-tests-use-a-secret-with-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase15.db'}")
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
        password = hash_password("phase-fifteen-password")

        def user(email: str, *, platform: bool = False) -> User:
            row = User(
                email=email,
                full_name=email.split("@")[0].title(),
                password_hash=password,
                is_active=True,
                is_platform_admin=platform,
            )
            database.add(row)
            database.flush()
            return row

        org = Organization(name="Harbor Hotel", slug="harbor-hotel", organization_type=OrganizationType.HOTEL)
        other = Organization(name="Other Org", slug="other-org", organization_type=OrganizationType.RESIDENTIAL)
        database.add_all([org, other])
        database.flush()
        ids: dict[str, int] = {"org": org.id, "other": other.id}
        people = {
            "manager": (org, MembershipRole.MANAGER),
            "resident": (org, MembershipRole.RESIDENT),
            "resident2": (org, MembershipRole.RESIDENT),
            "staff": (org, MembershipRole.STAFF),
            "other_manager": (other, MembershipRole.MANAGER),
            "other_resident": (other, MembershipRole.RESIDENT),
        }
        for key, (organization, role) in people.items():
            row = user(f"{key}@p15.test")
            ids[key] = row.id
            membership = OrganizationMembership(
                organization_id=organization.id,
                user_id=row.id,
                role=role,
                status=MembershipStatus.ACTIVE,
            )
            database.add(membership)
            database.flush()
            ids[f"{key}_membership"] = membership.id
        ids["platform"] = user("platform@p15.test", platform=True).id
        ids["platform2"] = user("platform2@p15.test", platform=True).id
        database.commit()
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": "Bearer " + token}


def org_url(org: int, suffix: str) -> str:
    return f"/api/v1/organizations/{org}/{suffix}"


P = "/api/v1/platform"
PLATFORM_GETS = [
    "/stats",
    "/operations",
    "/organizations",
    "/organizations/{org}",
    "/audit-logs",
    "/settings",
]


# ------------------------------------------------------ authorization
def test_every_platform_endpoint_rejects_anonymous_and_non_admins(client, world) -> None:
    paths = [p.format(org=world["org"], user=world["resident"]) for p in PLATFORM_GETS]
    for path in paths:
        assert client.get(P + path).status_code == 401, path
        for actor in ("manager", "staff", "resident", "other_manager"):
            assert client.get(P + path, headers=headers(world[actor])).status_code == 403, (path, actor)
    body = {"is_active": False, "confirm": True}
    for actor in ("manager", "staff", "resident"):
        h = headers(world[actor])
        assert client.post(f"{P}/organizations/{world['org']}/status", json=body, headers=h).status_code == 403
        assert client.put(f"{P}/settings", json={"values": {"registration_enabled": False}}, headers=h).status_code == 403
    assert client.post(f"{P}/organizations/{world['org']}/status", json=body).status_code == 401


def test_platform_admin_has_no_organization_data_access_by_role(client, world) -> None:
    admin = headers(world["platform"])
    org = world["org"]
    assert client.get(org_url(org, "dashboard"), headers=admin).status_code == 403
    assert client.get(org_url(org, "conversations"), headers=admin).status_code == 403
    assert client.get(org_url(org, "spaces"), headers=admin).status_code == 403
    assert client.get(f"{P}/stats", headers=admin).status_code == 200


# ------------------------------------------------------ stats / directories
def test_stats_reflect_real_data(client, world) -> None:
    data = client.get(f"{P}/stats", headers=headers(world["platform"])).json()
    assert data["organizations"] == {"total": 2, "active": 2, "suspended": 0}
    assert data["users"]["total"] == 8
    assert data["memberships"]["active_by_role"]["MANAGER"] == 2
    assert data["memberships"]["active_by_role"]["RESIDENT"] == 3
    assert data["pending_invitations"] == 0


def test_organization_directory_search_filter_sort_paginate(client, world) -> None:
    admin = headers(world["platform"])
    everything = client.get(f"{P}/organizations", headers=admin).json()
    assert everything["total"] == 2
    first = everything["items"][0]
    assert first["name"] == "Harbor Hotel"
    assert first["member_count"] == 4
    # v2 privacy wall: counts only, never names or emails of people inside.
    assert "administrators" not in first
    assert first["members_by_role"]["MANAGER"] == 1
    assert "@" not in client.get(f"{P}/organizations", headers=admin).text
    assert client.get(f"{P}/organizations?q=other", headers=admin).json()["total"] == 1
    assert client.get(f"{P}/organizations?q=%25", headers=admin).json()["total"] == 0
    assert client.get(f"{P}/organizations?organization_type=HOTEL", headers=admin).json()["total"] == 1
    assert client.get(f"{P}/organizations?is_active=false", headers=admin).json()["total"] == 0
    page = client.get(f"{P}/organizations?limit=1&offset=1&sort=name&direction=desc", headers=admin).json()
    assert page["total"] == 2 and len(page["items"]) == 1 and page["items"][0]["name"] == "Harbor Hotel"
    assert client.get(f"{P}/organizations?sort=password", headers=admin).status_code == 422
    assert client.get(f"{P}/organizations?limit=0", headers=admin).status_code == 422
    assert client.get(f"{P}/organizations/9999", headers=admin).status_code == 404


def test_hq_has_no_people_directory(client, world) -> None:
    """v2: the HQ console no longer lists, inspects or edits people (Stage 1)."""
    admin = headers(world["platform"])
    for path in ("/users", f"/users/{world['resident']}", "/admins", "/invitations"):
        assert client.get(P + path, headers=admin).status_code == 404, path
    body = {"is_active": False, "confirm": True}
    assert client.post(f"{P}/users/{world['resident']}/status", json=body, headers=admin).status_code == 404
    assert client.post(
        f"{P}/memberships/{world['resident_membership']}", json={"role": "STAFF", "confirm": True}, headers=admin
    ).status_code == 404
    detail = client.get(f"{P}/organizations/{world['org']}", headers=admin)
    assert detail.status_code == 200
    assert "memberships" not in detail.json() and "invitations" not in detail.json()
    assert "@" not in detail.text and "Resident" not in detail.text
    assert detail.json()["members_by_role"]["RESIDENT"] >= 1


# ------------------------------------------------------ status changes
def test_suspending_organization_requires_confirm_audits_and_blocks_members(client, world, session_factory) -> None:
    admin, org = headers(world["platform"]), world["org"]
    path = f"{P}/organizations/{org}/status"
    assert client.post(path, json={"is_active": False}, headers=admin).status_code == 422
    done = client.post(path, json={"is_active": False, "confirm": True, "reason": "Abuse"}, headers=admin)
    assert done.status_code == 200 and done.json()["is_active"] is False
    assert client.get(org_url(org, "dashboard"), headers=headers(world["manager"])).status_code in {403, 404}
    with session_factory() as database:
        assert database.get(Organization, org).is_active is False
        assert database.scalar(select(OrganizationMembership).where(OrganizationMembership.organization_id == org))
    assert client.post(path, json={"is_active": False, "confirm": True}, headers=admin).status_code == 409
    back = client.post(path, json={"is_active": True, "confirm": True}, headers=admin)
    assert back.json()["is_active"] is True
    assert client.get(org_url(org, "dashboard"), headers=headers(world["manager"])).status_code == 200
    actions = [r["action"] for r in client.get(f"{P}/audit-logs", headers=admin).json()["items"]]
    assert "ORGANIZATION_SUSPENDED" in actions and "ORGANIZATION_REACTIVATED" in actions


# ------------------------------------------------------ audit log
def test_audit_search_filters_pagination_and_immutability(client, world, session_factory) -> None:
    admin = headers(world["platform"])
    for flag in (False, True):
        client.post(
            f"{P}/organizations/{world['org']}/status", json={"is_active": flag, "confirm": True}, headers=admin
        )
    everything = client.get(f"{P}/audit-logs", headers=admin).json()
    assert everything["total"] == 2
    assert everything["items"][0]["action"] == "ORGANIZATION_REACTIVATED"
    assert everything["items"][0]["actor_email"] == "platform@p15.test"
    assert client.get(f"{P}/audit-logs?limit=1&offset=1", headers=admin).json()["items"].__len__() == 1
    assert client.get(f"{P}/audit-logs?organization_id={world['org']}", headers=admin).json()["total"] == 2
    assert client.get(f"{P}/audit-logs?user_id={world['resident']}", headers=admin).json()["total"] == 0
    assert client.get(f"{P}/audit-logs?q=suspended", headers=admin).json()["total"] == 1
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert client.get(f"{P}/audit-logs", params={"start": future}, headers=admin).json()["total"] == 0
    assert client.get(f"{P}/audit-logs?outcome=MAYBE", headers=admin).status_code == 422
    for verb in (client.put, client.patch, client.delete):
        assert verb(f"{P}/audit-logs", headers=admin).status_code == 405


# ------------------------------------------------------ settings
def test_settings_persist_validate_and_are_enforced(client, world) -> None:
    admin = headers(world["platform"])
    listed = client.get(f"{P}/settings", headers=admin).json()["items"]
    assert {item["key"] for item in listed} == {"registration_enabled", "conversations_enabled"}
    assert all(item["value"] is True and item["is_default"] for item in listed)
    assert client.put(f"{P}/settings", json={"values": {"nope": True}}, headers=admin).status_code == 422
    assert client.put(f"{P}/settings", json={"values": {"registration_enabled": "no"}}, headers=admin).status_code == 422
    assert client.put(f"{P}/settings", json={"values": {}}, headers=admin).status_code == 422

    saved = client.put(f"{P}/settings", json={"values": {"registration_enabled": False}}, headers=admin)
    assert saved.status_code == 200
    reread = {i["key"]: i["value"] for i in client.get(f"{P}/settings", headers=admin).json()["items"]}
    assert reread["registration_enabled"] is False
    registration = {
        "full_name": "New Person",
        "email": "new@p15.test",
        "password": "A-very-long-password-1",
        "organization_name": "New Org",
        "organization_type": "HOTEL",
    }
    blocked = client.post("/api/v1/auth/register", json=registration)
    assert blocked.status_code == 403
    client.put(f"{P}/settings", json={"values": {"registration_enabled": True}}, headers=admin)
    assert client.post("/api/v1/auth/register", json=registration).status_code == 201


def test_conversations_switch_blocks_writes_not_access_rules(client, world) -> None:
    admin, org = headers(world["platform"]), world["org"]
    client.put(f"{P}/settings", json={"values": {"conversations_enabled": False}}, headers=admin)
    body = {"subject": "Hello", "body": "Is the gym open?"}
    assert client.post(org_url(org, "conversations"), json=body, headers=headers(world["resident"])).status_code == 403
    assert client.get(org_url(org, "conversations"), headers=headers(world["resident"])).status_code == 200
    client.put(f"{P}/settings", json={"values": {"conversations_enabled": True}}, headers=admin)
    assert client.post(org_url(org, "conversations"), json=body, headers=headers(world["resident"])).status_code == 201
    assert client.post(org_url(org, "conversations"), json=body, headers=headers(world["other_manager"])).status_code == 403


def test_operations_never_fakes_unavailable_sources(client, world) -> None:
    data = client.get(f"{P}/operations", headers=headers(world["platform"])).json()
    assert data["database"]["status"] == "ok"
    assert data["application_errors"]["captured"] is False
    assert data["email_delivery"]["captured"] is False
    assert "Traceback" not in str(data)


def test_dashboard_configs_stay_independent_per_org(client, world, session_factory) -> None:
    sections = [{"widget": "maintenance", "visible": True}]
    manager = headers(world["manager"])
    client.put(org_url(world["org"], "experience/layouts/RESIDENT"), json={"sections": sections}, headers=manager)
    client.post(org_url(world["org"], "experience/layouts/RESIDENT/publish"), headers=manager)
    admin = headers(world["platform"])
    client.put(f"{P}/settings", json={"values": {"conversations_enabled": False}}, headers=admin)
    with session_factory() as database:
        layouts = database.scalars(select(DashboardLayout)).all()
        assert {row.organization_id for row in layouts} == {world["org"]}
    detail = client.get(f"{P}/organizations/{world['org']}", headers=admin).json()
    resident_layout = next(item for item in detail["dashboard_layouts"] if item["role"] == "RESIDENT")
    assert resident_layout["is_published"] is True
    other_detail = client.get(f"{P}/organizations/{world['other']}", headers=admin).json()
    assert all(not item["is_published"] for item in other_detail["dashboard_layouts"])


# ------------------------------------------------------ space visibility
def create_space(client, world, **overrides):
    body = {"name": "Rooftop Lounge", "room_type": "COMMON", **overrides}
    return client.post(org_url(world["org"], "spaces"), json=body, headers=headers(world["manager"]))


def names(response) -> list[str]:
    return [item["name"] for item in response.json()["items"]]


def test_manager_space_is_visible_to_residents_and_staff_even_when_not_bookable(client, world) -> None:
    created = create_space(client, world)
    assert created.status_code == 201
    assert created.json()["is_bookable"] is False
    for actor in ("manager", "resident", "resident2", "staff"):
        listing = client.get(org_url(world["org"], "spaces"), headers=headers(world[actor]))
        assert "Rooftop Lounge" in names(listing), actor
    only_bookable = client.get(org_url(world["org"], "spaces?bookable_only=true"), headers=headers(world["resident"]))
    assert names(only_bookable) == []


def test_space_updates_and_publication_are_reflected(client, world) -> None:
    space = create_space(client, world, is_bookable=True).json()
    resident = headers(world["resident"])
    path = org_url(world["org"], f"spaces/{space['id']}")
    assert names(client.get(org_url(world["org"], "spaces?bookable_only=true"), headers=resident)) == ["Rooftop Lounge"]
    assert client.patch(path, json={"name": "Sky Lounge"}, headers=headers(world["manager"])).status_code == 200
    assert names(client.get(org_url(world["org"], "spaces"), headers=resident)) == ["Sky Lounge"]
    client.patch(path, json={"is_active": False}, headers=headers(world["manager"]))
    assert names(client.get(org_url(world["org"], "spaces"), headers=resident)) == []
    manager_view = client.get(org_url(world["org"], "spaces?include_inactive=true"), headers=headers(world["manager"]))
    assert names(manager_view) == ["Sky Lounge"]
    resident_inactive = client.get(org_url(world["org"], "spaces?include_inactive=true"), headers=resident)
    assert resident_inactive.status_code == 403


def test_space_tenant_and_role_restrictions(client, world) -> None:
    space = create_space(client, world, is_bookable=True).json()
    org = world["org"]
    assert client.get(org_url(org, "spaces"), headers=headers(world["other_resident"])).status_code == 403
    assert client.get(org_url(world["other"], "spaces"), headers=headers(world["resident"])).status_code == 403
    for actor in ("resident", "staff"):
        denied = client.post(
            org_url(org, "spaces"), json={"name": "X", "room_type": "COMMON"}, headers=headers(world[actor])
        )
        assert denied.status_code == 403
        assert client.patch(
            org_url(org, f"spaces/{space['id']}"), json={"name": "Hack"}, headers=headers(world[actor])
        ).status_code == 403
    cross = client.patch(
        org_url(world["other"], f"spaces/{space['id']}"), json={"name": "Hack"}, headers=headers(world["other_manager"])
    )
    assert cross.status_code in {403, 404}
    created_elsewhere = client.post(
        org_url(world["other"], "spaces"), json={"name": "Y", "room_type": "COMMON"}, headers=headers(world["manager"])
    )
    assert created_elsewhere.status_code == 403


# ------------------------------------------------------ workflows
def test_conversation_privacy_between_residents_and_reply_notifies(client, world, session_factory) -> None:
    org = world["org"]
    started = client.post(
        org_url(org, "conversations"),
        json={"subject": "Key card", "body": "My card stopped working"},
        headers=headers(world["resident"]),
    )
    assert started.status_code == 201
    conversation_id = started.json()["id"]
    path = org_url(org, f"conversations/{conversation_id}")
    assert client.get(path, headers=headers(world["resident2"])).status_code in {403, 404}
    assert client.get(path, headers=headers(world["other_manager"])).status_code in {403, 404}
    assert client.get(path, headers=headers(world["manager"])).status_code == 200
    reply = client.post(path + "/messages", json={"body": "Pick up a new one at reception"}, headers=headers(world["manager"]))
    assert reply.status_code == 200
    with session_factory() as database:
        rows = database.scalars(
            select(Notification).where(
                Notification.resource_type == "CONVERSATION",
                Notification.recipient_user_id == world["resident"],
            )
        ).all()
        assert len(rows) == 1


def test_maintenance_flow_reaches_manager_and_assigned_staff_only(client, world) -> None:
    org = world["org"]
    created = client.post(
        org_url(org, "maintenance-requests"),
        json={"title": "Leak", "description": "Water under the sink", "category": "PLUMBING"},
        headers=headers(world["resident"]),
    )
    assert created.status_code == 201
    rid = created.json()["id"]
    assert client.get(org_url(org, "maintenance-requests"), headers=headers(world["manager"])).json()["total"] == 1
    assert client.get(org_url(org, f"maintenance-requests/{rid}"), headers=headers(world["resident2"])).status_code == 404
    assert client.get(org_url(org, f"maintenance-requests/{rid}"), headers=headers(world["staff"])).status_code == 404
    denied = client.post(
        org_url(org, f"maintenance-requests/{rid}/assignments"),
        json={"staff_membership_id": world["staff_membership"]},
        headers=headers(world["staff"]),
    )
    assert denied.status_code == 403
    assigned = client.post(
        org_url(org, f"maintenance-requests/{rid}/assignments"),
        json={"staff_membership_id": world["staff_membership"]},
        headers=headers(world["manager"]),
    )
    assert assigned.status_code == 200
    assert client.get(org_url(org, f"maintenance-requests/{rid}"), headers=headers(world["staff"])).status_code == 200
    assert client.get(org_url(world["other"], f"maintenance-requests/{rid}"), headers=headers(world["other_manager"])).status_code == 404
