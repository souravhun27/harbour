"""Harbour v2 Stage 3: building / floor / common-area scopes.

The heart of this file is a *test grid*: every actor (position × scope) is run
against every scoped endpoint for every place (Building A floor 1, Building A
floor 2, Building B, a common area, and an unlocated request). The expected
answer always comes from one rule (``EXPECTED_COVERAGE``), so the endpoints are
checked against each other as well as against the rule.
"""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.scopes import Scope, managers_covering, scope_for
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import (
    AssignmentStatus,
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    Priority,
    RequestStatus,
    RoomType,
    ScopeKind,
)
from app.db.models import (
    AuditLog,
    Building,
    Floor,
    MaintenanceAssignment,
    MaintenanceRequest,
    MembershipScope,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "v2-stage-three-tests-use-a-secret-with-at-least-32-bytes"
O = "/api/v1/organizations"
PLACES = ("A1", "A2", "B1", "COMMON", "NONE")

# actor -> places it covers. Owner/co-admin/org manager cover everything.
EXPECTED_COVERAGE: dict[str, set[str]] = {
    "owner": set(PLACES),
    "coadmin": set(PLACES),
    "mgr_org": set(PLACES),
    "mgr_A": {"A1", "A2"},
    "mgr_floorA1": {"A1"},
    "mgr_common": {"COMMON"},
    "mgr_A_common": {"A1", "A2", "COMMON"},
}
MANAGERS = tuple(EXPECTED_COVERAGE)


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'v2_stage3.db'}")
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


def _member(database, org, key, role, password_hash):
    user = User(email=f"{key}@s3.test", full_name=f"Person {key}", password_hash=password_hash, is_active=True)
    database.add(user)
    database.flush()
    membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE)
    database.add(membership)
    database.flush()
    return user, membership


def _scope_rows(database, org, membership, *, common=False, buildings=(), floors=()):
    if common:
        database.add(MembershipScope(organization_id=org.id, membership_id=membership.id, kind=ScopeKind.COMMON_AREAS))
    for building_id in buildings:
        database.add(MembershipScope(organization_id=org.id, membership_id=membership.id, kind=ScopeKind.BUILDING, building_id=building_id))
    for floor_id in floors:
        database.add(MembershipScope(organization_id=org.id, membership_id=membership.id, kind=ScopeKind.FLOOR, floor_id=floor_id))


@pytest.fixture
def world(session_factory) -> dict:
    with session_factory() as database:
        password_hash = hash_password("v2-stage-three-password")
        org = Organization(
            name="Lake View", slug="lake-view", organization_type=OrganizationType.RESIDENTIAL,
            settings={"timezone": "UTC"},
        )
        database.add(org)
        database.flush()
        a = Building(organization_id=org.id, name="Tower A")
        b = Building(organization_id=org.id, name="Tower B")
        database.add_all([a, b])
        database.flush()
        a1 = Floor(organization_id=org.id, building_id=a.id, floor_number=1)
        a2 = Floor(organization_id=org.id, building_id=a.id, floor_number=2)
        b1 = Floor(organization_id=org.id, building_id=b.id, floor_number=1)
        database.add_all([a1, a2, b1])
        database.flush()
        rooms = {
            "A1": Room(organization_id=org.id, name="A-101", room_type=RoomType.MEETING, capacity=6, building_id=a.id, floor_id=a1.id, is_bookable=True),
            "A2": Room(organization_id=org.id, name="A-201", room_type=RoomType.MEETING, capacity=6, building_id=a.id, floor_id=a2.id, is_bookable=True),
            "B1": Room(organization_id=org.id, name="B-101", room_type=RoomType.MEETING, capacity=6, building_id=b.id, floor_id=b1.id, is_bookable=True),
            "COMMON": Room(organization_id=org.id, name="Main gate", room_type=RoomType.MEETING, capacity=6, is_bookable=True),
        }
        database.add_all(rooms.values())
        database.flush()

        ids: dict = {"org": org.id, "A": a.id, "B": b.id, "floorA1": a1.id, "floorA2": a2.id, "floorB1": b1.id}
        ids["rooms"] = {place: room.id for place, room in rooms.items()}
        people = {
            "owner": MembershipRole.OWNER,
            "coadmin": MembershipRole.ORGANIZATION_ADMIN,
            "mgr_org": MembershipRole.MANAGER,
            "mgr_A": MembershipRole.MANAGER,
            "mgr_floorA1": MembershipRole.MANAGER,
            "mgr_common": MembershipRole.MANAGER,
            "mgr_A_common": MembershipRole.MANAGER,
            "staff_org": MembershipRole.STAFF,
            "staff_A": MembershipRole.STAFF,
            "staff_B": MembershipRole.STAFF,
            "resident": MembershipRole.RESIDENT,
        }
        memberships = {}
        for key, role in people.items():
            user, membership = _member(database, org, key, role, password_hash)
            ids[key] = user.id
            ids[f"{key}_m"] = membership.id
            memberships[key] = membership
        _scope_rows(database, org, memberships["mgr_A"], buildings=[a.id])
        _scope_rows(database, org, memberships["mgr_floorA1"], floors=[a1.id])
        _scope_rows(database, org, memberships["mgr_common"], common=True)
        _scope_rows(database, org, memberships["mgr_A_common"], common=True, buildings=[a.id])
        _scope_rows(database, org, memberships["staff_A"], buildings=[a.id])
        _scope_rows(database, org, memberships["staff_B"], buildings=[b.id])

        requests = {}
        for place in PLACES:
            request = MaintenanceRequest(
                organization_id=org.id, created_by=ids["resident"],
                room_id=ids["rooms"].get(place), title=f"Leak at {place}", description="Water",
                category="Plumbing", priority=Priority.MEDIUM, status=RequestStatus.OPEN,
            )
            database.add(request)
            database.flush()
            requests[place] = request.id
        ids["requests"] = requests
        database.commit()
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=10)}, SECRET, algorithm=JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


def place_of_request(world, request_id: int) -> str:
    return next(p for p, rid in world["requests"].items() if rid == request_id)


# ======================================================================
# Pure scope rule
# ======================================================================
def test_scope_rule_unit() -> None:
    whole = Scope()
    tower = Scope(whole_organization=False, building_ids=frozenset({1}))
    floor = Scope(whole_organization=False, floor_ids=frozenset({10}))
    common = Scope(whole_organization=False, common_areas=True)
    assert whole.covers_location(None, None, located=False)
    assert not tower.covers_location(None, None, located=False)
    assert tower.covers_location(1, 10) and not tower.covers_location(2, 20)
    assert tower.covers_location(None, 10, floor_building_id=1)
    assert floor.covers_location(1, 10) and not floor.covers_location(1, 11)
    assert common.covers_location(None, None) and not common.covers_location(1, None)
    floor_buildings = {10: 1, 11: 1, 20: 2}
    assert whole.includes(tower, floor_buildings)
    assert tower.includes(floor, floor_buildings)
    assert not floor.includes(tower, floor_buildings)
    assert not tower.includes(common, floor_buildings)
    assert not tower.includes(whole, floor_buildings)


# ======================================================================
# The grid: manager position × scope × endpoint × place
# ======================================================================
@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_maintenance_list_detail_and_notes(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    h = headers(world[actor])
    listed = client.get(f"{O}/{world['org']}/maintenance-requests?limit=100", headers=h)
    assert listed.status_code == 200, listed.text
    seen = {place_of_request(world, item["id"]) for item in listed.json()["items"]}
    assert seen == expected, (actor, seen)
    for place, request_id in world["requests"].items():
        base = f"{O}/{world['org']}/maintenance-requests/{request_id}"
        want = 200 if place in expected else 404
        assert client.get(base, headers=h).status_code == want, (actor, place, "detail")
        assert client.get(f"{base}/timeline", headers=h).status_code == want, (actor, place, "timeline")
        note = client.post(f"{base}/notes", json={"note": "Checked"}, headers=h)
        assert note.status_code == (201 if place in expected else 404), (actor, place, "note", note.text)
        patch = client.patch(base, json={"title": f"Leak at {place} (checked)"}, headers=h)
        assert patch.status_code == want, (actor, place, "update")


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_assign_and_cancel(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    h = headers(world[actor])
    for place, request_id in world["requests"].items():
        base = f"{O}/{world['org']}/maintenance-requests/{request_id}"
        assigned = client.post(f"{base}/assignments", json={"staff_membership_id": world["staff_org_m"]}, headers=h)
        assert assigned.status_code == (200 if place in expected else 404), (actor, place, assigned.text)
        cancelled = client.post(f"{base}/cancel", json={"note": "Duplicate"}, headers=h)
        assert cancelled.status_code == (200 if place in expected else 404), (actor, place, "cancel")


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_room_on_call(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    for place, room_id in world["rooms"].items():
        response = client.get(f"{O}/{world['org']}/rooms/{room_id}/on-call", headers=headers(world[actor]))
        assert response.status_code == (200 if place in expected else 404), (actor, place)


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_analytics_and_csv(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    h = headers(world[actor])
    data = client.get(f"{O}/{world['org']}/analytics", headers=h)
    assert data.status_code == 200, data.text
    assert data.json()["summary"]["total"] == len(expected), actor
    rooms_in_scope = {p for p in expected if p != "NONE"}
    assert data.json()["spaces"]["total"] == len(rooms_in_scope), actor
    csv_text = client.get(f"{O}/{world['org']}/analytics/export/maintenance", headers=h).text
    for place in PLACES:
        assert (f"Leak at {place}" in csv_text) == (place in expected), (actor, place, "csv")


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_spaces_and_bookings(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    rooms_in_scope = {p for p in expected if p != "NONE"}
    h = headers(world[actor])
    listed = client.get(f"{O}/{world['org']}/spaces?include_inactive=true&limit=100", headers=h)
    assert listed.status_code == 200, listed.text
    names = {item["name"] for item in listed.json()["items"]}
    room_names = {"A1": "A-101", "A2": "A-201", "B1": "B-101", "COMMON": "Main gate"}
    assert names == {room_names[p] for p in rooms_in_scope}, (actor, names)
    # A resident books every space; the manager only sees and decides the ones in scope.
    start = (datetime.now(UTC) + timedelta(days=5)).replace(hour=10, minute=0, second=0, microsecond=0, tzinfo=None)
    bookings = {}
    for index, (place, room_id) in enumerate(world["rooms"].items()):
        created = client.post(
            f"{O}/{world['org']}/spaces/{room_id}/bookings",
            json={"start_local": (start + timedelta(hours=index)).isoformat(), "end_local": (start + timedelta(hours=index, minutes=30)).isoformat(), "attendee_count": 2},
            headers=headers(world["resident"]),
        )
        assert created.status_code == 201, created.text
        bookings[place] = created.json()["id"]
    listed_bookings = client.get(f"{O}/{world['org']}/bookings?manager=true&limit=100", headers=h)
    assert listed_bookings.status_code == 200, listed_bookings.text
    seen = {item["id"] for item in listed_bookings.json()["items"]}
    assert seen == {bookings[p] for p in rooms_in_scope}, actor
    for place, booking_id in bookings.items():
        decided = client.post(f"{O}/{world['org']}/bookings/{booking_id}/confirm", json={}, headers=h)
        assert decided.status_code == (200 if place in rooms_in_scope else 404), (actor, place, decided.text)
        patched = client.patch(f"{O}/{world['org']}/spaces/{world['rooms'][place]}", json={"description": "Checked"}, headers=h)
        assert patched.status_code == (200 if place in rooms_in_scope else 404), (actor, place, "space")


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_qr_resources(client, world, actor) -> None:
    expected = EXPECTED_COVERAGE[actor]
    rooms_in_scope = {p for p in expected if p != "NONE"}
    h = headers(world[actor])
    resources = client.get(f"/api/v1/organizations/{world['org']}/qr/resources?limit=100", headers=h)
    assert resources.status_code == 200, resources.text
    room_ids = {r["target_id"] for r in resources.json()["items"] if r["target_type"] == "ROOM"}
    assert room_ids == {world["rooms"][p] for p in rooms_in_scope}, actor
    for place, room_id in world["rooms"].items():
        created = client.post(
            f"/api/v1/organizations/{world['org']}/qr-codes", json={"target_type": "ROOM", "target_id": room_id}, headers=h
        )
        if place in rooms_in_scope:
            assert created.status_code in (201, 409), (actor, place, created.text)
        else:
            assert created.status_code == 404, (actor, place)


@pytest.mark.parametrize("actor", MANAGERS)
def test_grid_building_structure(client, world, actor) -> None:
    whole = EXPECTED_COVERAGE[actor] == set(PLACES)
    h = headers(world[actor])
    new = client.post(f"{O}/{world['org']}/buildings", json={"name": f"Annex {actor}"}, headers=h)
    assert new.status_code == (201 if whole else 403), (actor, new.text)
    for key in ("A", "B"):
        owns_building = whole or (key == "A" and actor in {"mgr_A", "mgr_A_common"})
        patched = client.patch(f"{O}/{world['org']}/buildings/{world[key]}", json={"address": "Pune"}, headers=h)
        assert patched.status_code == (200 if owns_building else 403), (actor, key)
        floor = client.post(f"{O}/{world['org']}/buildings/{world[key]}/floors", json={"floor_number": 9}, headers=h)
        assert floor.status_code == (201 if owns_building else 403), (actor, key, floor.text)


# ======================================================================
# Staff: assignment only inside their area
# ======================================================================
@pytest.mark.parametrize("staff", ["staff_org", "staff_A", "staff_B"])
def test_staff_can_only_be_given_jobs_in_their_area(client, world, staff) -> None:
    covers = {"staff_org": set(PLACES), "staff_A": {"A1", "A2"}, "staff_B": {"B1"}}[staff]
    h = headers(world["owner"])
    for place, request_id in world["requests"].items():
        response = client.post(
            f"{O}/{world['org']}/maintenance-requests/{request_id}/assignments",
            json={"staff_membership_id": world[f"{staff}_m"]},
            headers=h,
        )
        assert response.status_code == (200 if place in covers else 409), (staff, place)


def test_residents_and_staff_are_not_narrowed(client, world) -> None:
    resident = client.get(f"{O}/{world['org']}/maintenance-requests?limit=100", headers=headers(world["resident"]))
    assert len(resident.json()["items"]) == len(PLACES)  # their own requests, wherever they are


# ======================================================================
# Setting areas
# ======================================================================
def area(client, world, actor, target, **body):
    payload = {"whole_organization": False, "common_areas": False, "building_ids": [], "floor_ids": [], **body}
    return client.put(f"{O}/{world['org']}/members/{world[target + '_m']}/area", json=payload, headers=headers(world[actor]))


def test_admins_set_any_area_and_it_is_logged(client, world, session_factory) -> None:
    response = area(client, world, "coadmin", "mgr_org", building_ids=[world["B"]])
    assert response.status_code == 200, response.text
    assert response.json()["label"] == "Tower B"
    with session_factory() as database:
        log = database.scalar(select(AuditLog).where(AuditLog.action == "SCOPE_CHANGED"))
        assert log is not None and log.details["to"]["building_ids"] == [world["B"]]
    back = area(client, world, "owner", "mgr_org", whole_organization=True)
    assert back.status_code == 200 and back.json()["whole_organization"] is True


def test_managers_set_staff_areas_only_within_their_own(client, world) -> None:
    assert area(client, world, "mgr_A", "staff_org", floor_ids=[world["floorA2"]]).status_code == 200
    assert area(client, world, "mgr_A", "staff_org", building_ids=[world["B"]]).status_code == 403
    assert area(client, world, "mgr_A", "staff_org", whole_organization=True).status_code == 403
    assert area(client, world, "mgr_A", "staff_org", common_areas=True).status_code == 403
    assert area(client, world, "mgr_org", "mgr_A", whole_organization=True).status_code == 403  # managers' areas: admins only
    assert area(client, world, "staff_A", "staff_B", building_ids=[world["A"]]).status_code == 403


def test_area_validation(client, world) -> None:
    assert area(client, world, "owner", "staff_A").status_code == 422  # empty
    assert area(client, world, "owner", "staff_A", building_ids=[99999]).status_code == 422
    assert area(client, world, "owner", "resident", common_areas=True).status_code == 409  # residents have no area
    assert area(client, world, "owner", "coadmin", common_areas=True).status_code == 409  # admins always whole
    assert area(client, world, "mgr_org", "mgr_org", common_areas=True).status_code == 403  # own area
    options = client.get(f"{O}/{world['org']}/area-options", headers=headers(world["mgr_A"])).json()
    assert options["can_give_whole_organization"] is False
    assert [b["name"] for b in options["buildings"]] == ["Tower A"]


def test_losing_an_area_returns_open_jobs_to_the_queue(client, world, session_factory) -> None:
    owner = headers(world["owner"])
    for place in ("A1", "A2"):
        response = client.post(
            f"{O}/{world['org']}/maintenance-requests/{world['requests'][place]}/assignments",
            json={"staff_membership_id": world["staff_A_m"]}, headers=owner,
        )
        assert response.status_code == 200
    client.post(f"{O}/{world['org']}/maintenance-requests/{world['requests']['A2']}/start", headers=headers(world["staff_A"]))
    changed = area(client, world, "owner", "staff_A", floor_ids=[world["floorA1"]])
    assert changed.status_code == 200
    assert changed.json()["jobs_returned_to_queue"] == [world["requests"]["A2"]]
    with session_factory() as database:
        moved = database.get(MaintenanceRequest, world["requests"]["A2"])
        kept = database.get(MaintenanceRequest, world["requests"]["A1"])
        assert moved.status == RequestStatus.OPEN and kept.status == RequestStatus.ASSIGNED
        open_assignments = database.scalars(
            select(MaintenanceAssignment).where(MaintenanceAssignment.maintenance_request_id == moved.id, MaintenanceAssignment.ended_at.is_(None))
        ).all()
        assert open_assignments == []
    staff_list = client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(world["staff_A"])).json()["items"]
    assert [item["id"] for item in staff_list] == [world["requests"]["A1"]]


def test_deactivating_staff_returns_their_jobs(client, world, session_factory) -> None:
    owner = headers(world["owner"])
    client.post(
        f"{O}/{world['org']}/maintenance-requests/{world['requests']['B1']}/assignments",
        json={"staff_membership_id": world["staff_B_m"]}, headers=owner,
    )
    assert client.post(f"{O}/{world['org']}/members/{world['staff_B_m']}/deactivate", headers=owner).status_code == 200
    with session_factory() as database:
        assert database.get(MaintenanceRequest, world["requests"]["B1"]).status == RequestStatus.OPEN
        assert database.scalar(select(AuditLog).where(AuditLog.action == "JOBS_RETURNED_TO_QUEUE")) is not None


def test_notifications_go_to_managers_covering_the_place(session_factory, world) -> None:
    with session_factory() as database:
        gate = database.get(Room, world["rooms"]["COMMON"])
        b_room = database.get(Room, world["rooms"]["B1"])
        gate_people = set(managers_covering(database, world["org"], gate))
        b_people = set(managers_covering(database, world["org"], b_room))
    assert world["mgr_common"] in gate_people and world["mgr_A"] not in gate_people
    assert world["owner"] in b_people and world["mgr_org"] in b_people
    assert not {world["mgr_A"], world["mgr_common"], world["mgr_floorA1"]} & b_people


def test_my_area_and_member_area_views(client, world) -> None:
    mine = client.get(f"{O}/{world['org']}/my-area", headers=headers(world["mgr_A_common"])).json()
    assert mine["label"] == "Common areas, Tower A"
    owner = client.get(f"{O}/{world['org']}/my-area", headers=headers(world["owner"])).json()
    assert owner["whole_organization"] is True and owner["scoped"] is False
    viewed = client.get(f"{O}/{world['org']}/members/{world['mgr_floorA1_m']}/area", headers=headers(world["mgr_org"])).json()
    assert viewed["label"] == "Tower A · Floor 1"
    assert client.get(f"{O}/{world['org']}/members/{world['mgr_floorA1_m']}/area", headers=headers(world["staff_A"])).status_code == 403


def test_scope_for_defaults_to_whole_organization(session_factory, world) -> None:
    with session_factory() as database:
        staff = database.get(OrganizationMembership, world["staff_org_m"])
        assert scope_for(database, staff).whole_organization
        resident = database.get(OrganizationMembership, world["resident_m"])
        assert scope_for(database, resident).whole_organization


# ======================================================================
# Migration
# ======================================================================
def test_migration_creates_and_drops_membership_scopes(tmp_path) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'stage3_migration.db'}"
    config = Config(str(backend / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = build_engine(url)
    assert "membership_scopes" in inspect(engine).get_table_names()
    command.downgrade(config, "c3d9e1f4a7b2")
    assert "membership_scopes" not in inspect(build_engine(url)).get_table_names()
    engine.dispose()
