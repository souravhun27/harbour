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
from app.db.enums import (
    AssetStatus,
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    RoomType,
)
from app.db.models import (
    Asset,
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app


TEST_SECRET = "maintenance-api-tests-use-a-secret-with-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'maintenance-tests.db'}")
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


def add_membership(
    database: Session,
    organization: Organization,
    user: User,
    role: MembershipRole,
    *,
    active: bool = True,
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role=role,
        status=MembershipStatus.ACTIVE if active else MembershipStatus.INACTIVE,
    )
    database.add(membership)
    database.flush()
    return membership


@pytest.fixture
def actors(session_factory: sessionmaker[Session]) -> dict[str, int]:
    with session_factory() as database:
        password_hash = hash_password("maintenance-test-password")

        def user(
            email: str, *, active: bool = True, platform_admin: bool = False
        ) -> User:
            row = User(
                email=email,
                full_name=email.split("@")[0].title(),
                password_hash=password_hash,
                is_active=active,
                is_platform_admin=platform_admin,
            )
            database.add(row)
            database.flush()
            return row

        org_a = Organization(
            name="Maintenance North",
            slug="maintenance-north",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        org_b = Organization(
            name="Maintenance South",
            slug="maintenance-south",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        database.add_all([org_a, org_b])
        database.flush()
        manager = user("manager@example.test")
        resident = user("resident@example.test")
        another_resident = user("another@example.test")
        staff = user("staff@example.test")
        inactive_staff = user("inactive-staff@example.test")
        disabled_staff = user("disabled-staff@example.test", active=False)
        outsider = user("outsider@example.test")
        platform_admin = user("platform@example.test", platform_admin=True)
        manager_member = add_membership(database, org_a, manager, MembershipRole.MANAGER)
        resident_member = add_membership(database, org_a, resident, MembershipRole.RESIDENT)
        another_member = add_membership(
            database, org_a, another_resident, MembershipRole.RESIDENT
        )
        staff_member = add_membership(database, org_a, staff, MembershipRole.STAFF)
        inactive_staff_member = add_membership(
            database, org_a, inactive_staff, MembershipRole.STAFF, active=False
        )
        disabled_staff_member = add_membership(
            database, org_a, disabled_staff, MembershipRole.STAFF
        )
        add_membership(database, org_b, outsider, MembershipRole.RESIDENT)
        other_room = Room(
            organization_id=org_b.id,
            name="Other tenant room",
            room_type=RoomType.COMMON,
        )
        database.add(other_room)
        database.flush()
        other_asset = Asset(
            organization_id=org_b.id,
            room_id=other_room.id,
            name="Other tenant asset",
            asset_type="EQUIPMENT",
            asset_status=AssetStatus.ACTIVE,
        )
        database.add(other_asset)
        database.commit()
        return {
            "organization": org_a.id,
            "other_organization": org_b.id,
            "manager": manager.id,
            "resident": resident.id,
            "another_resident": another_resident.id,
            "staff": staff.id,
            "disabled_staff": disabled_staff.id,
            "outsider": outsider.id,
            "platform_admin": platform_admin.id,
            "manager_member": manager_member.id,
            "resident_member": resident_member.id,
            "another_member": another_member.id,
            "staff_member": staff_member.id,
            "inactive_staff_member": inactive_staff_member.id,
            "disabled_staff_member": disabled_staff_member.id,
            "other_room": other_room.id,
            "other_asset": other_asset.id,
        }


def bearer(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def create_request(
    client: TestClient, organization_id: int, user_id: int, **overrides
) -> dict:
    payload = {
        "title": "Leaking sink",
        "description": "Water is dripping under the kitchen sink.",
        "category": "PLUMBING",
        **overrides,
    }
    return client.post(
        f"/api/v1/organizations/{organization_id}/maintenance-requests",
        headers=bearer(user_id),
        json=payload,
    )


def test_resident_creates_request_and_cannot_spoof_status(
    client: TestClient, actors: dict[str, int]
) -> None:
    response = create_request(client, actors["organization"], actors["resident"])
    assert response.status_code == 201
    assert response.json()["status"] == "OPEN"
    assert response.json()["created_by"] == actors["resident"]
    assert response.json()["status_history"][0]["new_status"] == "OPEN"

    spoof = create_request(
        client,
        actors["organization"],
        actors["resident"],
        status="COMPLETED",
        created_by=actors["manager"],
    )
    assert spoof.status_code == 422


def test_request_endpoints_require_authentication(
    client: TestClient, actors: dict[str, int]
) -> None:
    response = client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests"
    )
    assert response.status_code == 401


def test_inactive_user_and_membership_cannot_use_maintenance_api(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    disabled_user = client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["disabled_staff"]),
    )
    assert disabled_user.status_code == 401
    with session_factory.begin() as database:
        database.get(OrganizationMembership, actors["resident_member"]).status = (
            MembershipStatus.INACTIVE
        )
    inactive_membership = client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["resident"]),
    )
    assert inactive_membership.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"title": " ", "description": "Issue", "category": "GENERAL"},
        {"title": "Issue", "description": " ", "category": "GENERAL"},
        {"title": "Issue", "description": "Issue details", "category": " "},
        {
            "title": "Issue",
            "description": "Issue details",
            "category": "GENERAL",
            "priority": "CRITICAL",
        },
    ],
)
def test_invalid_request_fields_are_rejected(
    client: TestClient, actors: dict[str, int], payload: dict[str, str]
) -> None:
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["resident"]),
        json=payload,
    )
    assert response.status_code == 422


def test_resident_visibility_is_private_and_tenant_scoped(
    client: TestClient, actors: dict[str, int]
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    path = f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}"
    assert client.get(path, headers=bearer(actors["resident"])).status_code == 200
    assert client.get(path, headers=bearer(actors["another_resident"])).status_code == 404
    assert client.get(
        f"/api/v1/organizations/{actors['other_organization']}/maintenance-requests/{request_id}",
        headers=bearer(actors["outsider"]),
    ).status_code == 404
    assert client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["platform_admin"]),
    ).status_code == 404
    listed = client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["another_resident"]),
    )
    assert listed.status_code == 200
    assert listed.json()["items"] == []


def test_assignment_lifecycle_records_history_and_completion(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    organization_id = actors["organization"]
    created = create_request(client, organization_id, actors["resident"])
    request_id = created.json()["id"]
    manager_headers = bearer(actors["manager"])
    staff_headers = bearer(actors["staff"])
    base = f"/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}"

    assigned = client.post(
        f"{base}/assignments",
        headers=manager_headers,
        json={"staff_membership_id": actors["staff_member"]},
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "ASSIGNED"
    assert assigned.json()["current_assignment"]["staff_membership_id"] == actors["staff_member"]

    assert client.post(f"{base}/start", headers=staff_headers).json()["status"] == "IN_PROGRESS"
    held = client.post(f"{base}/hold", headers=staff_headers, json={"note": "Waiting for parts"})
    assert held.status_code == 200
    assert held.json()["status"] == "ON_HOLD"
    resumed = client.post(f"{base}/resume", headers=staff_headers, json={})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "IN_PROGRESS"
    completed = client.post(
        f"{base}/complete", headers=staff_headers, json={"note": "Seal replaced"}
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["status"] == "COMPLETED"
    assert body["completed_at"] is not None
    assert [entry["new_status"] for entry in body["status_history"]] == [
        "OPEN",
        "ASSIGNED",
        "IN_PROGRESS",
        "ON_HOLD",
        "IN_PROGRESS",
        "COMPLETED",
    ]
    assert [note["note"] for note in body["work_notes"]] == [
        "Waiting for parts",
        "Seal replaced",
    ]
    with session_factory() as database:
        assignment = database.scalar(
            select(MaintenanceAssignment).where(
                MaintenanceAssignment.maintenance_request_id == request_id
            )
        )
        assert assignment is not None
        assert assignment.ended_at is not None
        assert assignment.status.value == "COMPLETED"
        assert len(
            database.scalars(
                select(MaintenanceRequestStatusHistory).where(
                    MaintenanceRequestStatusHistory.maintenance_request_id == request_id
                )
            ).all()
        ) == 6


def test_invalid_transition_does_not_change_request_or_history(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}/complete",
        headers=bearer(actors["resident"]),
        json={},
    )
    assert response.status_code == 403
    with session_factory() as database:
        request = database.get(MaintenanceRequest, request_id)
        history = database.scalars(
            select(MaintenanceRequestStatusHistory).where(
                MaintenanceRequestStatusHistory.maintenance_request_id == request_id
            )
        ).all()
        assert request is not None and request.status.value == "OPEN"
        assert len(history) == 1


@pytest.mark.parametrize("membership_key", ["resident_member", "inactive_staff_member"])
def test_manager_cannot_assign_ineligible_membership(
    client: TestClient,
    actors: dict[str, int],
    membership_key: str,
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{created.json()['id']}/assignments",
        headers=bearer(actors["manager"]),
        json={"staff_membership_id": actors[membership_key]},
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "membership_key",
    ["inactive_staff_member", "disabled_staff_member"],
)
def test_manager_cannot_assign_inactive_staff(
    client: TestClient, actors: dict[str, int], membership_key: str
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{created.json()['id']}/assignments",
        headers=bearer(actors["manager"]),
        json={"staff_membership_id": actors[membership_key]},
    )
    assert response.status_code == 404


def test_manager_cannot_assign_staff_from_another_organization(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as database:
        user = User(
            email="other-staff@example.test",
            full_name="Other Staff",
            password_hash=hash_password("maintenance-test-password"),
        )
        database.add(user)
        database.flush()
        organization = database.get(Organization, actors["other_organization"])
        membership = add_membership(database, organization, user, MembershipRole.STAFF)
        database.commit()
        other_staff_id = membership.id
    created = create_request(client, actors["organization"], actors["resident"])
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{created.json()['id']}/assignments",
        headers=bearer(actors["manager"]),
        json={"staff_membership_id": other_staff_id},
    )
    assert response.status_code == 404


def test_assignment_history_survives_reassignment(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as database:
        second_staff = User(
            email="second-staff@example.test",
            full_name="Second Staff",
            password_hash=hash_password("maintenance-test-password"),
        )
        database.add(second_staff)
        database.flush()
        second_member = add_membership(
            database,
            database.get(Organization, actors["organization"]),
            second_staff,
            MembershipRole.STAFF,
        )
        database.commit()
        second_member_id = second_member.id
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    path = f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}/assignments"
    manager_headers = bearer(actors["manager"])
    first = client.post(
        path,
        headers=manager_headers,
        json={"staff_membership_id": actors["staff_member"]},
    )
    second = client.post(
        path,
        headers=manager_headers,
        json={"staff_membership_id": second_member_id},
    )
    assert first.status_code == 200 and second.status_code == 200
    assert len(second.json()["assignment_history"]) == 2
    assert second.json()["current_assignment"]["staff_membership_id"] == second_member_id
    with session_factory() as database:
        history = database.scalars(
            select(MaintenanceAssignment)
            .where(MaintenanceAssignment.maintenance_request_id == request_id)
            .order_by(MaintenanceAssignment.id)
        ).all()
        assert len(history) == 2
        assert history[0].ended_at is not None
        assert history[1].ended_at is None


def test_staff_sees_only_assigned_work_and_cannot_assign(
    client: TestClient, actors: dict[str, int]
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    url = f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}"
    assert client.get(url, headers=bearer(actors["staff"])).status_code == 404
    forbidden = client.post(
        f"{url}/assignments",
        headers=bearer(actors["staff"]),
        json={"staff_membership_id": actors["staff_member"]},
    )
    assert forbidden.status_code == 403


def test_manager_can_unassign_and_reopen_assigned_request(
    client: TestClient, actors: dict[str, int]
) -> None:
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    base = (
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}"
    )
    assigned = client.post(
        f"{base}/assignments",
        headers=bearer(actors["manager"]),
        json={"staff_membership_id": actors["staff_member"]},
    )
    assert assigned.status_code == 200
    unassigned = client.post(f"{base}/unassign", headers=bearer(actors["manager"]))
    assert unassigned.status_code == 200
    assert unassigned.json()["status"] == "OPEN"
    assert unassigned.json()["current_assignment"] is None
    assert [item["new_status"] for item in unassigned.json()["status_history"]] == [
        "OPEN",
        "ASSIGNED",
        "OPEN",
    ]


@pytest.mark.parametrize(
    ("state", "canceller"),
    [
        ("OPEN", "resident"),
        ("ASSIGNED", "resident"),
        ("IN_PROGRESS", "staff"),
        ("ON_HOLD", "manager"),
    ],
)
def test_permitted_cancellation_transitions(
    client: TestClient,
    actors: dict[str, int],
    state: str,
    canceller: str,
) -> None:
    organization_id = actors["organization"]
    created = create_request(client, organization_id, actors["resident"])
    request_id = created.json()["id"]
    base = f"/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}"
    staff_headers = bearer(actors["staff"])
    if state != "OPEN":
        assignment = client.post(
            f"{base}/assignments",
            headers=bearer(actors["manager"]),
            json={"staff_membership_id": actors["staff_member"]},
        )
        assert assignment.status_code == 200
    if state in {"IN_PROGRESS", "ON_HOLD"}:
        assert client.post(f"{base}/start", headers=staff_headers).status_code == 200
    if state == "ON_HOLD":
        assert (
            client.post(
                f"{base}/hold",
                headers=staff_headers,
                json={"note": "Waiting for access."},
            ).status_code
            == 200
        )
    cancelled = client.post(
        f"{base}/cancel",
        headers=bearer(actors[canceller]),
    )
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["status"] == "CANCELLED"
    assert body["status_history"][-1]["previous_status"] == state


def test_inactive_organization_and_membership_reject_maintenance(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    with session_factory.begin() as database:
        database.get(Organization, actors["organization"]).is_active = False
    response = create_request(client, actors["organization"], actors["resident"])
    assert response.status_code == 404
    listing = client.get(
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests",
        headers=bearer(actors["resident"]),
    )
    assert listing.status_code == 404


def test_resident_cannot_raise_priority_and_notes_are_append_only(
    client: TestClient, actors: dict[str, int]
) -> None:
    elevated = create_request(
        client,
        actors["organization"],
        actors["resident"],
        priority="URGENT",
    )
    assert elevated.status_code == 403
    created = create_request(client, actors["organization"], actors["resident"])
    request_id = created.json()["id"]
    path = (
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests/{request_id}"
    )
    empty_note = client.post(
        f"{path}/notes",
        headers=bearer(actors["resident"]),
        json={"note": "   "},
    )
    assert empty_note.status_code == 422
    note = client.post(
        f"{path}/notes",
        headers=bearer(actors["resident"]),
        json={"note": "Please inspect the valve."},
    )
    assert note.status_code == 201
    assert note.json()["note"] == "Please inspect the valve."


def test_cross_organization_room_and_asset_references_are_rejected(
    client: TestClient, actors: dict[str, int]
) -> None:
    for field, value in (
        ("room_id", actors["other_room"]),
        ("asset_id", actors["other_asset"]),
    ):
        response = create_request(
            client,
            actors["organization"],
            actors["resident"],
            **{field: value},
        )
        assert response.status_code == 404


def test_filters_pagination_and_manager_scope(
    client: TestClient, actors: dict[str, int]
) -> None:
    create_request(client, actors["organization"], actors["resident"])
    create_request(
        client,
        actors["organization"],
        actors["another_resident"],
        title="Broken heater",
        category="HEATING",
    )
    manager_url = f"/api/v1/organizations/{actors['organization']}/maintenance-requests"
    response = client.get(
        f"{manager_url}?status=OPEN&priority=MEDIUM&category=PLUMBING&limit=1&offset=0",
        headers=bearer(actors["manager"]),
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1
    ascending = client.get(
        f"{manager_url}?sort=created_asc", headers=bearer(actors["manager"])
    )
    assert [item["id"] for item in ascending.json()["items"]] == sorted(
        item["id"] for item in ascending.json()["items"]
    )
    future = client.get(
        f"{manager_url}?created_from=2099-01-01T00:00:00Z",
        headers=bearer(actors["manager"]),
    )
    assert future.status_code == 200 and future.json()["items"] == []
    naive_time = client.get(
        f"{manager_url}?created_from=2099-01-01T00:00:00",
        headers=bearer(actors["manager"]),
    )
    assert naive_time.status_code == 422
    invalid_pagination = client.get(
        f"{manager_url}?limit=101", headers=bearer(actors["manager"])
    )
    assert invalid_pagination.status_code == 422
    outsider_list = client.get(
        f"/api/v1/organizations/{actors['other_organization']}/maintenance-requests",
        headers=bearer(actors["manager"]),
    )
    assert outsider_list.status_code == 404


def test_resident_can_filter_and_search_own_request_history(
    client: TestClient, actors: dict[str, int]
) -> None:
    organization_id = actors["organization"]
    resident_headers = bearer(actors["resident"])
    manager_headers = bearer(actors["manager"])
    staff_headers = bearer(actors["staff"])
    open_request = create_request(
        client,
        organization_id,
        actors["resident"],
        title="Open kitchen tap",
    )
    completed_request = create_request(
        client,
        organization_id,
        actors["resident"],
        title="Completed laundry leak",
    )
    request_id = completed_request.json()["id"]
    base = (
        f"/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}"
    )
    assignment = client.post(
        f"{base}/assignments",
        headers=manager_headers,
        json={"staff_membership_id": actors["staff_member"]},
    )
    assert assignment.status_code == 200
    assert client.post(f"{base}/start", headers=staff_headers).status_code == 200
    completed = client.post(
        f"{base}/complete",
        headers=staff_headers,
        json={"note": "Replaced the seal."},
    )
    assert completed.status_code == 200

    list_path = (
        f"/api/v1/organizations/{organization_id}/maintenance-requests"
    )
    active = client.get(
        list_path,
        headers=resident_headers,
        params={"status_group": "active"},
    )
    completed_list = client.get(
        list_path,
        headers=resident_headers,
        params={"status_group": "completed", "search": "laundry"},
    )
    first_page = client.get(
        list_path,
        headers=resident_headers,
        params={"limit": 1, "sort": "updated_desc"},
    )
    assert [item["id"] for item in active.json()["items"]] == [
        open_request.json()["id"]
    ]
    assert [item["id"] for item in completed_list.json()["items"]] == [request_id]
    assert completed_list.json()["total"] == 1
    assert first_page.json()["total"] == 2
    assert len(first_page.json()["items"]) == 1

    resident_detail = client.get(base, headers=resident_headers)
    body = resident_detail.json()
    assert resident_detail.status_code == 200
    assert body["current_assignment"] is None
    assert body["assignment_history"][0]["staff_name"] == "Maintenance team"
    assert body["assignment_history"][0]["staff_membership_id"] is None
    assert body["assignment_history"][0]["assigned_by_user_id"] is None
    assert body["assignment_history"][0]["assigned_by_name"] == "Maintenance team"
    assert body["work_notes"][0]["author_name"] == "Maintenance team"
    assert body["work_notes"][0]["author_user_id"] is None
    assert body["status_history"][-1]["actor_name"] == "Maintenance team"
    assert body["status_history"][-1]["actor_user_id"] is None
    assert "current_assignment" not in completed_list.json()["items"][0] or (
        completed_list.json()["items"][0]["current_assignment"] is None
    )


def test_staff_completed_assignment_history_is_scoped_read_only_and_filterable(
    client: TestClient, actors: dict[str, int]
) -> None:
    organization_id = actors["organization"]
    created = create_request(
        client,
        organization_id,
        actors["resident"],
        title="Completed boiler repair",
        category="Heating",
    )
    request_id = created.json()["id"]
    base = (
        f"/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}"
    )
    assigned = client.post(
        f"{base}/assignments",
        headers=bearer(actors["manager"]),
        json={"staff_membership_id": actors["staff_member"]},
    )
    assert assigned.status_code == 200
    assert client.post(
        f"{base}/start", headers=bearer(actors["staff"])
    ).status_code == 200
    completed = client.post(
        f"{base}/complete",
        headers=bearer(actors["staff"]),
        json={"note": "Boiler pressure restored."},
    )
    assert completed.status_code == 200

    list_path = (
        f"/api/v1/organizations/{organization_id}/maintenance-requests"
    )
    active = client.get(list_path, headers=bearer(actors["staff"]))
    history = client.get(
        list_path,
        headers=bearer(actors["staff"]),
        params={
            "assignment_scope": "history",
            "status": "COMPLETED",
            "priority": "MEDIUM",
            "category": "Heating",
            "search": "boiler",
            "completed_from": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "completed_to": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
    )
    assert active.status_code == 200 and active.json()["items"] == []
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["completed_at"] == completed.json()["completed_at"]

    detail = client.get(base, headers=bearer(actors["staff"]))
    body = detail.json()
    assert detail.status_code == 200
    assert body["assignment_history"][0]["staff_name"] == "You"
    assert body["assignment_history"][0]["assigned_by_user_id"] is None
    assert body["assignment_history"][0]["assigned_by_name"] == "Organization manager"
    assert body["work_notes"][0]["author_name"] == "You"
    assert body["work_notes"][0]["author_user_id"] is None
    assert body["status_history"][-1]["actor_name"] == "You"
    assert body["status_history"][-1]["actor_user_id"] is None
    assert client.post(
        f"{base}/notes",
        headers=bearer(actors["staff"]),
        json={"note": "This is too late."},
    ).status_code == 409

    not_assigned = client.get(
        f"{base}/timeline",
        headers=bearer(actors["another_resident"]),
    )
    assert not_assigned.status_code == 404


def test_maintenance_history_filters_validate_dates_and_scope(
    client: TestClient, actors: dict[str, int]
) -> None:
    path = (
        f"/api/v1/organizations/{actors['organization']}/maintenance-requests"
    )
    assert client.get(
        path,
        headers=bearer(actors["resident"]),
        params={"status_group": "active", "status": "OPEN"},
    ).status_code == 422
    assert client.get(
        path,
        headers=bearer(actors["resident"]),
        params={"assignment_scope": "history"},
    ).status_code == 403
    assert client.get(
        path,
        headers=bearer(actors["staff"]),
        params={
            "assignment_scope": "history",
            "completed_from": "2026-10-14T10:00:00",
        },
    ).status_code == 422
