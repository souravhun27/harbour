from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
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
)
from app.db.models import (
    MaintenanceAssignment,
    MaintenanceRequest,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.services.analytics import (
    _previous_period,
    _safe_pct_change,
    _sanitize_csv_value,
    generate_insights,
    resolution_times,
)

SECRET = "phase-sixteen-tests-use-a-secret-with-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase16.db'}")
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


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": "Bearer " + token}


def A(org: int, suffix: str = "") -> str:
    return f"/api/v1/organizations/{org}/analytics{suffix}"


def days_ago(days: float) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


@pytest.fixture
def world(session_factory) -> dict[str, int]:
    with session_factory() as db:
        pw = hash_password("phase-sixteen-password")
        org = Organization(name="Org A", slug="org-a", organization_type=OrganizationType.HOTEL)
        other = Organization(name="Org B", slug="org-b", organization_type=OrganizationType.HOSTEL)
        db.add_all([org, other])
        db.flush()
        ids: dict[str, int] = {"org": org.id, "other": other.id}
        people = {
            "manager": (org, MembershipRole.MANAGER),
            "staff": (org, MembershipRole.STAFF),
            "staff2": (org, MembershipRole.STAFF),
            "resident": (org, MembershipRole.RESIDENT),
            "resident2": (org, MembershipRole.RESIDENT),
            "other_manager": (other, MembershipRole.MANAGER),
            "other_resident": (other, MembershipRole.RESIDENT),
        }
        for key, (organization, role) in people.items():
            user = User(
                email=f"{key}@p16.test",
                full_name=key.title(),
                password_hash=pw,
                is_active=True,
                is_platform_admin=False,
            )
            db.add(user)
            db.flush()
            membership = OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role=role,
                status=MembershipStatus.ACTIVE,
            )
            db.add(membership)
            db.flush()
            ids[key] = user.id
            ids[f"{key}_m"] = membership.id
        admin = User(
            email="admin@p16.test",
            full_name="Admin",
            password_hash=pw,
            is_active=True,
            is_platform_admin=True,
        )
        db.add(admin)
        room = Room(
            organization_id=org.id, name="Boiler room", room_type=RoomType.OTHER, is_bookable=False
        )
        retired = Room(
            organization_id=org.id,
            name="Retired",
            room_type=RoomType.OTHER,
            is_bookable=True,
            is_active=False,
        )
        db.add_all([room, retired])
        db.flush()
        ids["admin"] = admin.id
        ids["room"] = room.id
        db.commit()
        return ids


def make_request(
    db: Session,
    ids: dict[str, int],
    *,
    org_key: str = "org",
    creator: str = "resident",
    title: str = "Leak",
    category: str = "Plumbing",
    priority: Priority = Priority.MEDIUM,
    status: RequestStatus = RequestStatus.OPEN,
    created: datetime | None = None,
    hours_to_complete: float | None = None,
    staff: str | None = None,
    assignment_status: AssignmentStatus = AssignmentStatus.ACTIVE,
    room: bool = False,
) -> MaintenanceRequest:
    created = created or days_ago(1)
    row = MaintenanceRequest(
        organization_id=ids[org_key],
        created_by=ids[creator],
        title=title,
        description="d",
        category=category,
        priority=priority,
        status=status,
        room_id=ids["room"] if room else None,
    )
    row.created_at = created
    if hours_to_complete is not None:
        row.completed_at = created + timedelta(hours=hours_to_complete)
    db.add(row)
    db.flush()
    if staff:
        db.add(
            MaintenanceAssignment(
                organization_id=ids[org_key],
                maintenance_request_id=row.id,
                assigned_staff_membership_id=ids[f"{staff}_m"],
                assigned_by_user_id=ids["manager"],
                assigned_at=created,
                status=assignment_status,
            )
        )
    return row


# ---------------------------------------------------------- pure helpers
def test_period_helpers_handle_zero_and_missing() -> None:
    assert _safe_pct_change(5, 0) is None
    assert _safe_pct_change(15, 10) == 50.0
    assert _previous_period(None, None) == (None, None)
    start = days_ago(7)
    end = datetime.now(UTC)
    prev_start, prev_end = _previous_period(start, end)
    assert prev_end == start
    assert prev_end - prev_start == end - start
    assert _previous_period(end, start) == (None, None)


def test_csv_sanitizer_blocks_formula_injection() -> None:
    for risky in ("=1+1", "+1", "-1", "@SUM(A1)"):
        assert _sanitize_csv_value(risky).startswith("'")
    assert _sanitize_csv_value("safe") == "safe"


# ---------------------------------------------------------- metrics
def test_counts_completion_and_resolution_match_records(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=10)
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=20)
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=60)
        make_request(db, world, status=RequestStatus.OPEN, priority=Priority.HIGH)
        make_request(db, world, status=RequestStatus.CANCELLED, category="Electrical")
        make_request(db, world, status=RequestStatus.COMPLETED)
        make_request(db, world, org_key="other", creator="other_resident")
        db.commit()
    data = client.get(A(world["org"]), headers=headers(world["manager"])).json()
    assert data["summary"]["total"] == 6
    assert data["summary"]["COMPLETED"] == 4
    assert data["summary"]["backlog"] == 1
    assert data["completion_rate"] == {"completed": 4, "total": 6, "rate": 66.7}
    assert data["resolution_times"]["count"] == 3
    assert data["resolution_times"]["average_hours"] == 30.0
    assert data["resolution_times"]["median_hours"] == 20.0
    assert data["by_priority"]["HIGH"] == 1
    assert {c["category"]: c["count"] for c in data["by_category"]} == {
        "Plumbing": 5,
        "Electrical": 1,
    }
    assert data["spaces"]["total"] == 2
    assert data["spaces"]["active"] == 1
    assert data["spaces"]["bookable"] == 0


def test_empty_dataset_has_no_fabricated_metrics(client, world) -> None:
    data = client.get(A(world["org"], "?preset=30d"), headers=headers(world["manager"])).json()
    assert data["summary"]["total"] == 0
    assert data["completion_rate"]["rate"] is None
    assert data["resolution_times"]["average_hours"] is None
    assert data["insights"] == []
    assert data["comparison"]["changes"]["total"]["percentage"] is None


def test_date_range_filters_and_previous_period_window(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, created=days_ago(2))
        make_request(db, world, created=days_ago(3))
        make_request(db, world, created=days_ago(10))
        make_request(db, world, created=days_ago(100))
        db.commit()
    h = headers(world["manager"])
    data = client.get(A(world["org"], "?preset=7d"), headers=h).json()
    assert data["summary"]["total"] == 2
    cmp = data["comparison"]
    assert cmp["previous"]["total"] == 1
    assert cmp["changes"]["total"] == {"absolute": 1, "percentage": 100.0}
    assert len(data["volume_over_time"]) == 2
    assert client.get(A(world["org"]), headers=h).json()["summary"]["total"] == 4


def test_filters_apply_consistently_to_report_and_export(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, title="Pipe", category="Plumbing", priority=Priority.HIGH)
        make_request(db, world, title="Light", category="Electrical")
        make_request(
            db, world, title="Tap", category="Plumbing",
            status=RequestStatus.COMPLETED, hours_to_complete=2,
        )
        db.commit()
    h = headers(world["manager"])
    query = "?category=Plumbing&status=OPEN"
    data = client.get(A(world["org"], query), headers=h).json()
    assert data["summary"]["total"] == 1
    csv = client.get(A(world["org"], "/export/maintenance" + query), headers=h)
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv.headers["content-disposition"]
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("ID,Title,Category")
    assert len(lines) == 2
    assert "Pipe" in lines[1] and "Light" not in csv.text and "Tap" not in csv.text


def test_invalid_inputs_are_rejected_not_500(client, world) -> None:
    h = headers(world["manager"])
    assert client.get(A(world["org"], "?preset=bogus"), headers=h).status_code == 422
    assert client.get(A(world["org"], "?status=NOPE"), headers=h).status_code == 422
    assert client.get(A(world["org"], "?priority=NOPE"), headers=h).status_code == 422
    assert client.get(A(world["org"], "?start=2026-01-01T00:00:00"), headers=h).status_code == 422
    bad = "?start=2026-02-01T00:00:00&end=2026-01-01T00:00:00"
    assert client.get(A(world["org"], bad), headers=h).status_code == 422
    assert client.get(A(world["org"], "/export/maintenance" + bad), headers=h).status_code == 422
    ok = "?start=2026-01-01T00:00:00&end=2026-02-01T00:00:00"
    assert client.get(A(world["org"], ok), headers=h).status_code == 200


def test_csv_escaping_and_formula_injection(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, title='=HYPERLINK("x"),"quoted"\nline')
        make_request(db, world, title="@cmd")
        db.commit()
    csv = client.get(A(world["org"], "/export/maintenance"), headers=headers(world["manager"])).text
    assert "'=HYPERLINK" in csv
    assert '""quoted""' in csv
    assert "'@cmd" in csv


# ---------------------------------------------------------- staff / resident
def test_staff_sees_only_own_assignments(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, staff="staff")
        make_request(
            db, world, staff="staff", status=RequestStatus.COMPLETED,
            hours_to_complete=4, assignment_status=AssignmentStatus.COMPLETED,
        )
        make_request(db, world, staff="staff2")
        make_request(db, world, staff="staff2")
        db.commit()
    data = client.get(A(world["org"], "/staff"), headers=headers(world["staff"])).json()
    assert set(data) == {"period", "personal"}
    assert data["personal"]["total_assignments"] == 2
    assert data["personal"]["active_assignments"] == 1
    assert data["personal"]["completed_assignments"] == 1
    assert data["personal"]["average_resolution_hours"] == 4.0
    other = client.get(A(world["org"], "/staff"), headers=headers(world["staff2"])).json()
    assert other["personal"]["total_assignments"] == 2


def test_resident_sees_only_own_requests(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, creator="resident")
        make_request(db, world, creator="resident", status=RequestStatus.COMPLETED, hours_to_complete=6)
        make_request(db, world, creator="resident2")
        db.commit()
    data = client.get(A(world["org"], "/resident"), headers=headers(world["resident"])).json()
    assert data["summary"]["total"] == 2
    assert data["resolution_times"]["count"] == 1
    csv = client.get(A(world["org"], "/export/resident"), headers=headers(world["resident"]))
    assert len(csv.text.strip().splitlines()) == 3
    other = client.get(A(world["org"], "/resident"), headers=headers(world["resident2"])).json()
    assert other["summary"]["total"] == 1


# ---------------------------------------------------------- authorization
def test_authorization_matrix(client, world) -> None:
    org, other = world["org"], world["other"]
    manager_only = [A(org), A(org, "/insights"), A(org, "/export/maintenance")]
    for path in manager_only:
        assert client.get(path).status_code == 401
        for actor in ("staff", "resident", "other_manager", "admin"):
            assert client.get(path, headers=headers(world[actor])).status_code == 403, (path, actor)
        assert client.get(path, headers=headers(world["manager"])).status_code == 200
    assert client.get(A(other), headers=headers(world["manager"])).status_code == 403
    assert client.get(A(other, "/export/maintenance"), headers=headers(world["manager"])).status_code == 403
    assert client.get(A(org, "/staff"), headers=headers(world["resident"])).status_code == 403
    assert client.get(A(org, "/resident"), headers=headers(world["staff"])).status_code == 403
    assert client.get(A(org, "/export/resident"), headers=headers(world["staff"])).status_code == 403
    assert client.get(A(org, "/resident"), headers=headers(world["other_resident"])).status_code == 403


def test_platform_analytics_authorization_and_content(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=3)
        make_request(db, world)
        make_request(db, world, org_key="other", creator="other_resident")
        db.commit()
    url = "/api/v1/platform/analytics"
    assert client.get(url).status_code == 401
    for actor in ("manager", "staff", "resident"):
        assert client.get(url, headers=headers(world[actor])).status_code == 403
    data = client.get(url + "?preset=30d", headers=headers(world["admin"])).json()
    assert data["organizations"]["total"] == 2
    assert data["maintenance"]["total_requests"] == 3
    assert data["maintenance"]["completed_requests"] == 1
    summaries = {s["name"]: s for s in data["organization_summaries"]}
    assert summaries["Org A"]["request_count"] == 2
    assert summaries["Org A"]["completion_rate"] == 50.0
    assert summaries["Org B"]["request_count"] == 1
    assert data["comparison"]["previous_period"] is not None
    assert data["comparison"]["total_requests"]["percentage"] is None
    assert "password" not in str(data).lower()


# ---------------------------------------------------------- insights
def insight_ids(db: Session, org: int, start=None, end=None) -> dict[str, dict]:
    return {i["id"]: i for i in generate_insights(db, org, start, end)}


def test_growing_backlog_rule_triggers_with_correct_percentage(session_factory, world) -> None:
    with session_factory() as db:
        for _ in range(10):
            make_request(db, world, created=days_ago(10))
        for _ in range(4):
            make_request(db, world, created=days_ago(40))
        db.commit()
        found = insight_ids(db, world["org"], days_ago(30), datetime.now(UTC))
    backlog = found["growing_backlog"]
    assert backlog["metric"] == 10 and backlog["previous_metric"] == 4
    assert backlog["percentage_change"] == 150.0
    assert "+150.0%" in backlog["explanation"]


def test_backlog_rule_silent_without_baseline(session_factory, world) -> None:
    with session_factory() as db:
        for _ in range(8):
            make_request(db, world, created=days_ago(5))
        db.commit()
        assert "growing_backlog" not in insight_ids(db, world["org"], days_ago(30), datetime.now(UTC))


def test_resolution_rule_requires_enough_completed_records(session_factory, world) -> None:
    with session_factory() as db:
        for _ in range(2):
            make_request(db, world, created=days_ago(5), status=RequestStatus.COMPLETED, hours_to_complete=50)
            make_request(db, world, created=days_ago(40), status=RequestStatus.COMPLETED, hours_to_complete=10)
        db.commit()
        window = (days_ago(30), datetime.now(UTC))
        assert "deteriorating_resolution" not in insight_ids(db, world["org"], *window)
        make_request(db, world, created=days_ago(6), status=RequestStatus.COMPLETED, hours_to_complete=50)
        make_request(db, world, created=days_ago(41), status=RequestStatus.COMPLETED, hours_to_complete=10)
        db.commit()
        found = insight_ids(db, world["org"], *window)
    assert found["deteriorating_resolution"]["percentage_change"] == 400.0


def test_category_workload_and_priority_rules(session_factory, world) -> None:
    with session_factory() as db:
        for _ in range(4):
            make_request(db, world, category="Plumbing", priority=Priority.URGENT, staff="staff")
        make_request(
            db, world, category="Electrical", staff="staff2",
            status=RequestStatus.COMPLETED, hours_to_complete=1,
            assignment_status=AssignmentStatus.COMPLETED,
        )
        db.commit()
        found = insight_ids(db, world["org"])
    assert "recurring_category_Plumbing" in found
    assert found["workload_imbalance"]["metric"] == 4
    assert found["high_priority_unresolved"]["metric"] == 4


def test_no_insights_when_data_is_insufficient(session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, category="Plumbing", priority=Priority.URGENT)
        make_request(db, world, category="Plumbing")
        db.commit()
        assert generate_insights(db, world["org"]) == []


def test_resolution_times_ignores_negative_values(session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=-5)
        make_request(db, world, status=RequestStatus.COMPLETED, hours_to_complete=8)
        db.commit()
        result = resolution_times(db, world["org"])
    assert result["count"] == 1
    assert result["average_hours"] == 8.0


def test_space_filter_by_room(client, session_factory, world) -> None:
    with session_factory() as db:
        make_request(db, world, room=True)
        make_request(db, world)
        db.commit()
    data = client.get(A(world["org"], f"?room_id={world['room']}"), headers=headers(world["manager"])).json()
    assert data["summary"]["total"] == 1
    top = data["spaces"]["top_maintenance_rooms"][0]
    assert top["room_name"] == "Boiler room" and top["request_count"] == 1
