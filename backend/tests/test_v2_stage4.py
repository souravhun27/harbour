"""Harbour v2 Stage 4: teams and simple routing (category [+ building] → team)."""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core import rate_limit
from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType, RequestStatus, RoomType, ScopeKind
from app.db.models import (
    AuditLog,
    Building,
    MaintenanceAssignment,
    MaintenanceRequest,
    MembershipScope,
    Organization,
    OrganizationMembership,
    Room,
    Team,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.services import qr_codes

SECRET = "v2-stage-four-tests-use-a-secret-with-at-least-32-bytes"
O = "/api/v1/organizations"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'v2_stage4.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch, tmp_path) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "private-storage")
    rate_limit._limiter.reset()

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
    rate_limit._limiter.reset()


@pytest.fixture
def world(session_factory) -> dict:
    with session_factory() as database:
        password_hash = hash_password("v2-stage-four-password")
        org = Organization(name="Palm Grove", slug="palm-grove", organization_type=OrganizationType.RESIDENTIAL, settings={"timezone": "UTC"})
        database.add(org)
        database.flush()
        a = Building(organization_id=org.id, name="Block A")
        b = Building(organization_id=org.id, name="Block B")
        database.add_all([a, b])
        database.flush()
        rooms = {
            "A": Room(organization_id=org.id, name="A-1", room_type=RoomType.COMMON, building_id=a.id),
            "B": Room(organization_id=org.id, name="B-1", room_type=RoomType.COMMON, building_id=b.id),
            "GATE": Room(organization_id=org.id, name="Gate", room_type=RoomType.COMMON),
        }
        database.add_all(rooms.values())
        database.flush()
        ids: dict = {"org": org.id, "A": a.id, "B": b.id, "rooms": {k: r.id for k, r in rooms.items()}}
        people = {
            "owner": MembershipRole.OWNER, "coadmin": MembershipRole.ORGANIZATION_ADMIN,
            "mgr": MembershipRole.MANAGER, "mgr_A": MembershipRole.MANAGER,
            "tech_all": MembershipRole.STAFF, "tech_A": MembershipRole.STAFF, "tech_B": MembershipRole.STAFF,
            "resident": MembershipRole.RESIDENT,
        }
        for key, role in people.items():
            user = User(email=f"{key}@s4.test", full_name=f"Person {key}", password_hash=password_hash, is_active=True)
            database.add(user)
            database.flush()
            membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE)
            database.add(membership)
            database.flush()
            ids[key], ids[f"{key}_m"] = user.id, membership.id
        for key, building in (("mgr_A", a), ("tech_A", a), ("tech_B", b)):
            database.add(MembershipScope(organization_id=org.id, membership_id=ids[f"{key}_m"], kind=ScopeKind.BUILDING, building_id=building.id))
        database.commit()
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=10)}, SECRET, algorithm=JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


def new_request(client, world, place: str, category: str, who: str = "resident") -> dict:
    response = client.post(
        f"{O}/{world['org']}/maintenance-requests",
        json={"title": f"{category} problem at {place}", "description": "Please fix", "category": category,
              "priority": "MEDIUM", "room_id": world["rooms"][place]},
        headers=headers(world[who]),
    )
    assert response.status_code == 201, response.text
    return response.json()


def assignee(client, world, request_id: int):
    detail = client.get(f"{O}/{world['org']}/maintenance-requests/{request_id}", headers=headers(world["mgr"])).json()
    current = detail["current_assignment"]
    return current["staff_membership_id"] if current else None


def make_team(client, world, name: str, *, auto_assign=False, rules=(), members=()) -> int:
    created = client.post(f"{O}/{world['org']}/teams", json={"name": name, "auto_assign": auto_assign}, headers=headers(world["owner"]))
    assert created.status_code == 201, created.text
    team_id = created.json()["id"]
    for rule in rules:
        body = rule if isinstance(rule, dict) else {"category": rule}
        assert client.post(f"{O}/{world['org']}/teams/{team_id}/rules", json=body, headers=headers(world["owner"])).status_code == 201
    for member in members:
        added = client.post(f"{O}/{world['org']}/teams/{team_id}/members", json={"membership_id": world[f"{member}_m"]}, headers=headers(world["owner"]))
        assert added.status_code == 201, added.text
    return team_id


# ------------------------------------------------------------------ routing basics
def test_without_rules_requests_stay_in_the_manager_queue(client, world) -> None:
    created = new_request(client, world, "A", "PLUMBING")
    assert created["team_id"] is None and created["status"] == "OPEN"


def test_template_teams_create_teams_and_rules(client, world) -> None:
    assert client.post(f"{O}/{world['org']}/teams/template", headers=headers(world["mgr"])).status_code == 403
    response = client.post(f"{O}/{world['org']}/teams/template", headers=headers(world["owner"]))
    assert response.status_code == 200, response.text
    teams = {t["name"]: t for t in response.json()["teams"]}
    assert set(teams) == {"Plumbing", "Electrical", "Security", "Cleaning"}
    assert {r["category"] for r in teams["Security"]["rules"]} == {"SECURITY", "SAFETY"}
    assert response.json()["template_teams_missing"] == []
    # Running it again adds nothing.
    again = client.post(f"{O}/{world['org']}/teams/template", headers=headers(world["owner"])).json()
    assert len(again["teams"]) == 4
    assert new_request(client, world, "A", "plumbing")["team_name"] == "Plumbing"  # case-insensitive
    assert new_request(client, world, "B", "ELECTRICAL")["team_name"] == "Electrical"
    assert new_request(client, world, "A", "GENERAL")["team_id"] is None


def test_building_rule_beats_general_rule_then_priority(client, world) -> None:
    general = make_team(client, world, "Plumbing", rules=["PLUMBING"])
    block_b = make_team(client, world, "Block B plumbers", rules=[{"category": "PLUMBING", "building_id": world["B"]}])
    assert new_request(client, world, "B", "PLUMBING")["team_id"] == block_b
    assert new_request(client, world, "A", "PLUMBING")["team_id"] == general
    first = make_team(client, world, "Electric low", rules=[{"category": "ELECTRICAL", "priority": 100}])
    second = make_team(client, world, "Electric high", rules=[{"category": "ELECTRICAL", "priority": 10}])
    assert new_request(client, world, "A", "ELECTRICAL")["team_id"] == second
    assert first != second


def test_routing_decisions_are_logged(client, world, session_factory) -> None:
    make_team(client, world, "Plumbing", rules=["PLUMBING"])
    created = new_request(client, world, "A", "PLUMBING")
    with session_factory() as database:
        log = database.scalar(select(AuditLog).where(AuditLog.action == "REQUEST_ROUTED", AuditLog.entity_id == str(created["id"])))
        assert log is not None and log.details["team_id"] == created["team_id"]


# ------------------------------------------------------------------ auto-assign
def test_auto_assign_picks_least_busy_member_who_covers_the_place(client, world) -> None:
    make_team(client, world, "Plumbing", auto_assign=True, rules=["PLUMBING"], members=["tech_A", "tech_B"])
    first = new_request(client, world, "A", "PLUMBING")
    assert first["status"] == "ASSIGNED"
    assert assignee(client, world, first["id"]) == world["tech_A_m"]
    in_b = new_request(client, world, "B", "PLUMBING")
    assert assignee(client, world, in_b["id"]) == world["tech_B_m"]
    # Nobody on the team covers the gate (a common area) → waits in the team queue.
    gate = new_request(client, world, "GATE", "PLUMBING")
    assert gate["status"] == "OPEN" and gate["team_name"] == "Plumbing" and gate["current_assignment"] is None


def test_auto_assign_balances_load(client, world) -> None:
    team = make_team(client, world, "Plumbing", auto_assign=True, rules=["PLUMBING"], members=["tech_A"])
    new_request(client, world, "A", "PLUMBING")  # tech_A now has one job
    client.post(f"{O}/{world['org']}/teams/{team}/members", json={"membership_id": world["tech_all_m"]}, headers=headers(world["owner"]))
    second = new_request(client, world, "A", "PLUMBING")
    assert assignee(client, world, second["id"]) == world["tech_all_m"]
    history = client.get(f"{O}/{world['org']}/maintenance-requests/{second['id']}", headers=headers(world["mgr"])).json()["assignment_history"]
    assert history[0]["assigned_by_name"] == "Harbour routing"


def test_public_qr_reports_are_routed(client, world, monkeypatch, session_factory) -> None:
    make_team(client, world, "Plumbing", auto_assign=True, rules=["PLUMBING"], members=["tech_all"])
    payloads: list[str] = []
    monkeypatch.setattr(qr_codes, "_qr_png", lambda p: payloads.append(p) or b"\x89PNG\r\n\x1a\n")
    created = client.post(f"{O}/{world['org']}/qr-codes", json={"target_type": "ROOM", "target_id": world["rooms"]["GATE"]}, headers=headers(world["mgr"]))
    assert created.status_code == 201, created.text
    token = payloads[0].rsplit("/", 1)[1]
    report = client.post(
        f"/api/v1/public/qr/{token}/reports",
        data={"reporter_name": "Visitor", "reporter_contact": "9999999999", "title": "Tap leaking", "description": "At the gate", "category": "PLUMBING"},
    )
    assert report.status_code == 201, report.text
    with session_factory() as database:
        request = database.scalar(select(MaintenanceRequest).where(MaintenanceRequest.title == "Tap leaking"))
        assert request.team_id is not None and request.status == RequestStatus.ASSIGNED
        assignment = database.scalar(select(MaintenanceAssignment).where(MaintenanceAssignment.maintenance_request_id == request.id))
        assert assignment.assigned_by_user_id is None


# ------------------------------------------------------------------ team queue
def test_team_queue_is_limited_to_team_and_area_and_can_be_claimed(client, world) -> None:
    make_team(client, world, "Plumbing", rules=["PLUMBING"], members=["tech_A", "tech_B"])
    job = new_request(client, world, "A", "PLUMBING")
    queue = lambda who: [i["id"] for i in client.get(f"{O}/{world['org']}/maintenance-requests?assignment_scope=team", headers=headers(world[who])).json()["items"]]
    assert queue("tech_A") == [job["id"]]
    assert queue("tech_B") == []  # outside Block B
    assert queue("tech_all") == []  # not on the team
    base = f"{O}/{world['org']}/maintenance-requests/{job['id']}"
    assert client.get(base, headers=headers(world["tech_A"])).status_code == 200
    assert client.get(base, headers=headers(world["tech_B"])).status_code == 404
    assert client.post(f"{base}/claim", headers=headers(world["tech_B"])).status_code == 404
    assert client.post(f"{base}/claim", headers=headers(world["mgr"])).status_code == 403
    claimed = client.post(f"{base}/claim", headers=headers(world["tech_A"]))
    assert claimed.status_code == 200 and claimed.json()["status"] == "ASSIGNED"
    assert client.post(f"{base}/claim", headers=headers(world["tech_A"])).status_code == 409
    assert queue("tech_A") == []
    mine = client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(world["tech_A"])).json()["items"]
    assert [i["id"] for i in mine] == [job["id"]]


def test_leaving_a_team_returns_jobs_to_the_team_queue(client, world, session_factory) -> None:
    team = make_team(client, world, "Plumbing", auto_assign=True, rules=["PLUMBING"], members=["tech_A"])
    job = new_request(client, world, "A", "PLUMBING")
    removed = client.delete(f"{O}/{world['org']}/teams/{team}/members/{world['tech_A_m']}", headers=headers(world["mgr"]))
    assert removed.status_code == 200, removed.text
    assert removed.json()["jobs_returned_to_team_queue"] == [job["id"]]
    with session_factory() as database:
        request = database.get(MaintenanceRequest, job["id"])
        assert request.status == RequestStatus.OPEN and request.team_id == team


def test_closing_a_team_returns_waiting_requests_to_manager_queue(client, world) -> None:
    team = make_team(client, world, "Plumbing", rules=["PLUMBING"])
    job = new_request(client, world, "A", "PLUMBING")
    closed = client.patch(f"{O}/{world['org']}/teams/{team}", json={"is_active": False}, headers=headers(world["coadmin"]))
    assert closed.status_code == 200
    detail = client.get(f"{O}/{world['org']}/maintenance-requests/{job['id']}", headers=headers(world["mgr"])).json()
    assert detail["team_id"] is None
    assert new_request(client, world, "A", "PLUMBING")["team_id"] is None  # closed teams don't receive work


# ------------------------------------------------------------------ managers
def test_manager_moves_requests_between_teams_and_filters(client, world) -> None:
    plumbing = make_team(client, world, "Plumbing", rules=["PLUMBING"])
    electrical = make_team(client, world, "Electrical", rules=["ELECTRICAL"])
    job = new_request(client, world, "A", "PLUMBING")
    other = new_request(client, world, "B", "GENERAL")
    url = f"{O}/{world['org']}/maintenance-requests/{job['id']}/team"
    moved = client.put(url, json={"team_id": electrical}, headers=headers(world["mgr"]))
    assert moved.status_code == 200 and moved.json()["team_name"] == "Electrical"
    assert client.put(url, json={"team_id": None}, headers=headers(world["mgr"])).json()["team_id"] is None
    assert client.put(url, json={"team_id": 99999}, headers=headers(world["mgr"])).status_code == 404
    assert client.put(url, json={"team_id": plumbing}, headers=headers(world["tech_A"])).status_code == 403
    b_url = f"{O}/{world['org']}/maintenance-requests/{other['id']}/team"
    assert client.put(b_url, json={"team_id": plumbing}, headers=headers(world["mgr_A"])).status_code == 404  # outside area
    unrouted = client.get(f"{O}/{world['org']}/maintenance-requests?unrouted=true", headers=headers(world["mgr"])).json()["items"]
    assert {i["id"] for i in unrouted} == {job["id"], other["id"]}
    client.put(url, json={"team_id": plumbing}, headers=headers(world["mgr"]))
    by_team = client.get(f"{O}/{world['org']}/maintenance-requests?team_id={plumbing}", headers=headers(world["mgr"])).json()["items"]
    assert [i["id"] for i in by_team] == [job["id"]]


def test_category_change_reroutes_unassigned_requests(client, world) -> None:
    electrical = make_team(client, world, "Electrical", rules=["ELECTRICAL"])
    job = new_request(client, world, "A", "GENERAL")
    patched = client.patch(f"{O}/{world['org']}/maintenance-requests/{job['id']}", json={"category": "ELECTRICAL"}, headers=headers(world["resident"]))
    assert patched.status_code == 200 and patched.json()["team_id"] == electrical


# ------------------------------------------------------------------ permissions
def test_who_can_manage_teams_and_members(client, world) -> None:
    org = world["org"]
    assert client.post(f"{O}/{org}/teams", json={"name": "X"}, headers=headers(world["mgr"])).status_code == 403
    team = make_team(client, world, "Plumbing")
    assert client.post(f"{O}/{org}/teams/{team}/rules", json={"category": "PLUMBING"}, headers=headers(world["mgr"])).status_code == 403
    add = lambda actor, member: client.post(f"{O}/{org}/teams/{team}/members", json={"membership_id": world[f"{member}_m"]}, headers=headers(world[actor])).status_code
    assert add("mgr_A", "tech_A") == 201
    assert add("mgr_A", "tech_B") == 403  # works outside Block A
    assert add("mgr_A", "tech_all") == 403
    assert add("mgr", "resident") == 409  # only staff join teams
    assert add("tech_all", "tech_B") == 403
    assert add("mgr", "tech_A") == 409  # already on the team
    assert client.post(f"{O}/{org}/teams", json={"name": "plumbing "}, headers=headers(world["owner"])).status_code in (201, 409)
    assert client.post(f"{O}/{org}/teams", json={"name": "Plumbing"}, headers=headers(world["owner"])).status_code == 409
    assert client.get(f"{O}/{org}/teams", headers=headers(world["tech_A"])).status_code == 403
    assert client.get(f"{O}/{org}/teams", headers=headers(world["mgr"])).status_code == 200
    mine = client.get(f"{O}/{org}/my-teams", headers=headers(world["tech_A"])).json()
    assert mine == {"teams": [{"id": team, "name": "Plumbing"}]}
    assert client.post(f"{O}/{org}/teams/{team}/rules", json={"category": "PLUMBING", "building_id": 99999}, headers=headers(world["owner"])).status_code == 422


def test_rules_can_be_removed(client, world) -> None:
    team = make_team(client, world, "Plumbing", rules=["PLUMBING"])
    rules = client.get(f"{O}/{world['org']}/teams", headers=headers(world["owner"])).json()["teams"][0]["rules"]
    assert client.delete(f"{O}/{world['org']}/routing-rules/{rules[0]['id']}", headers=headers(world["mgr"])).status_code == 403
    assert client.delete(f"{O}/{world['org']}/routing-rules/{rules[0]['id']}", headers=headers(world["owner"])).status_code == 200
    assert new_request(client, world, "A", "PLUMBING")["team_id"] is None
    assert team


# ------------------------------------------------------------------ migration
def test_migration_adds_and_removes_teams(tmp_path) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'stage4_migration.db'}"
    config = Config(str(backend / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = build_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {"teams", "team_members", "routing_rules"} <= tables
    assert "team_id" in {c["name"] for c in inspect(engine).get_columns("maintenance_requests")}
    command.downgrade(config, "d5f2a8c1e6b4")
    engine2 = build_engine(url)
    assert not {"teams", "team_members", "routing_rules"} & set(inspect(engine2).get_table_names())
    columns = {c["name"]: c for c in inspect(engine2).get_columns("maintenance_assignments")}
    assert columns["assigned_by_user_id"]["nullable"] is False
    engine.dispose()
    engine2.dispose()


def test_routing_the_waiting_backlog(client, world, session_factory) -> None:
    old = new_request(client, world, "A", "PLUMBING")  # created before any team exists
    other = new_request(client, world, "B", "CARPENTRY")
    team = make_team(client, world, "Plumbing", auto_assign=True, rules=["PLUMBING"], members=["tech_A"])
    assert client.post(f"{O}/{world['org']}/teams/route-waiting", headers=headers(world["mgr"])).status_code == 403
    result = client.post(f"{O}/{world['org']}/teams/route-waiting", headers=headers(world["owner"]))
    assert result.status_code == 200, result.text
    body = result.json()
    assert (body["checked"], body["routed"], body["auto_assigned"], body["still_in_manager_queue"]) == (2, 1, 1, 1)
    with session_factory() as database:
        assert database.get(MaintenanceRequest, old["id"]).team_id == team
        assert database.get(MaintenanceRequest, other["id"]).team_id is None
