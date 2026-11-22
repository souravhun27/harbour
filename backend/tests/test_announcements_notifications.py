from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType, RoomType
from app.db.models import (
    Announcement,
    Notification,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app


TEST_SECRET = "phase-ten-tests-use-a-secret-with-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase-ten-tests.db'}")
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


@pytest.fixture
def actors(session_factory: sessionmaker[Session]) -> dict[str, int]:
    with session_factory() as database:
        password_hash = hash_password("phase-ten-test-password")

        def add_user(email: str, *, active: bool = True) -> User:
            user = User(
                email=email,
                full_name=email.split("@")[0].replace(".", " ").title(),
                password_hash=password_hash,
                is_active=active,
            )
            database.add(user)
            database.flush()
            return user

        organization = Organization(
            name="Phase Ten House",
            slug="phase-ten-house",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        other_organization = Organization(
            name="Other Tenant",
            slug="phase-ten-other",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        database.add_all([organization, other_organization])
        database.flush()
        manager = add_user("manager@phase10.test")
        resident = add_user("resident@phase10.test")
        staff = add_user("staff@phase10.test")
        outsider = add_user("outsider@phase10.test")
        inactive_user = add_user("inactive@phase10.test", active=False)

        def membership(org: Organization, user: User, role: MembershipRole) -> int:
            row = OrganizationMembership(
                organization_id=org.id,
                user_id=user.id,
                role=role,
                status=MembershipStatus.ACTIVE,
            )
            database.add(row)
            database.flush()
            return row.id

        manager_membership = membership(
            organization, manager, MembershipRole.MANAGER
        )
        resident_membership = membership(
            organization, resident, MembershipRole.RESIDENT
        )
        staff_membership = membership(organization, staff, MembershipRole.STAFF)
        membership(other_organization, outsider, MembershipRole.RESIDENT)
        membership(organization, inactive_user, MembershipRole.RESIDENT)
        room = Room(
            organization_id=organization.id,
            name="Garden Room",
            room_type=RoomType.COMMON,
            capacity=12,
            is_bookable=True,
            is_active=True,
        )
        database.add(room)
        database.commit()
        return {
            "organization": organization.id,
            "other_organization": other_organization.id,
            "manager": manager.id,
            "resident": resident.id,
            "staff": staff.id,
            "outsider": outsider.id,
            "inactive_user": inactive_user.id,
            "manager_membership": manager_membership,
            "resident_membership": resident_membership,
            "staff_membership": staff_membership,
            "room": room.id,
        }


def _headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def _path(organization_id: int, suffix: str) -> str:
    return f"/api/v1/organizations/{organization_id}/{suffix}"


def test_announcement_draft_publish_audience_archive_and_idempotency(
    client: TestClient,
    actors: dict[str, int],
    session_factory: sessionmaker[Session],
) -> None:
    org_id = actors["organization"]
    manager_headers = _headers(actors["manager"])
    draft_response = client.post(
        _path(org_id, "announcements"),
        headers=manager_headers,
        json={
            "title": "Water maintenance",
            "body": "Water will be unavailable for a short service window.",
            "category": "MAINTENANCE",
            "audience": "STAFF",
            "is_pinned": True,
        },
    )
    assert draft_response.status_code == 201, draft_response.text
    draft = draft_response.json()
    assert draft["status"] == "DRAFT"

    assert client.get(
        _path(org_id, "announcements"), headers=_headers(actors["resident"])
    ).json()["total"] == 0
    assert client.get(
        _path(org_id, f"announcements/{draft['id']}"),
        headers=_headers(actors["resident"]),
    ).status_code == 404
    assert client.patch(
        _path(org_id, f"announcements/{draft['id']}"),
        headers=manager_headers,
        json={"title": "Updated water maintenance"},
    ).status_code == 200

    published = client.post(
        _path(org_id, f"announcements/{draft['id']}/publish"),
        headers=manager_headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "PUBLISHED"
    staff_feed = client.get(
        _path(org_id, "announcements"), headers=_headers(actors["staff"])
    )
    assert staff_feed.status_code == 200
    assert staff_feed.json()["items"][0]["title"] == "Updated water maintenance"
    assert client.get(
        _path(org_id, "announcements"), headers=_headers(actors["resident"])
    ).json()["total"] == 0

    repeated = client.post(
        _path(org_id, f"announcements/{draft['id']}/publish"),
        headers=manager_headers,
    )
    assert repeated.status_code == 200
    assert client.patch(
        _path(org_id, f"announcements/{draft['id']}"),
        headers=manager_headers,
        json={"title": "Cannot edit after publication"},
    ).status_code == 409
    pinned = client.post(
        _path(org_id, f"announcements/{draft['id']}/pin"),
        headers=manager_headers,
    )
    assert pinned.status_code == 200
    assert pinned.json()["is_pinned"] is True
    unpinned = client.post(
        _path(org_id, f"announcements/{draft['id']}/unpin"),
        headers=manager_headers,
    )
    assert unpinned.status_code == 200
    assert unpinned.json()["is_pinned"] is False
    with session_factory() as database:
        notifications = database.scalars(
            select(Notification).where(
                Notification.organization_id == org_id,
                Notification.recipient_user_id == actors["staff"],
            )
        ).all()
        assert len(notifications) == 1
        assert notifications[0].event_key is not None
        assert notifications[0].destination == f"/app/announcements/{draft['id']}"
        assert database.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_user_id == actors["manager"]
            )
        ) == 0

    archived = client.post(
        _path(org_id, f"announcements/{draft['id']}/archive"),
        headers=manager_headers,
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "ARCHIVED"
    assert client.get(
        _path(org_id, "announcements"), headers=_headers(actors["staff"])
    ).json()["total"] == 0


def test_announcement_and_notification_authorization_is_tenant_scoped(
    client: TestClient,
    actors: dict[str, int],
    session_factory: sessionmaker[Session],
) -> None:
    org_id = actors["organization"]
    draft_response = client.post(
        _path(org_id, "announcements"),
        headers=_headers(actors["manager"]),
        json={"title": "All members", "body": "Shared update."},
    )
    assert draft_response.status_code == 201
    announcement_id = draft_response.json()["id"]
    assert client.post(
        _path(org_id, f"announcements/{announcement_id}/publish"),
        headers=_headers(actors["manager"]),
    ).status_code == 200
    second = client.post(
        _path(org_id, "announcements"),
        headers=_headers(actors["manager"]),
        json={"title": "Second update", "body": "Another member update."},
    )
    assert second.status_code == 201
    assert client.post(
        _path(org_id, f"announcements/{second.json()['id']}/publish"),
        headers=_headers(actors["manager"]),
    ).status_code == 200

    assert client.post(
        _path(org_id, "announcements"),
        headers=_headers(actors["resident"]),
        json={"title": "No", "body": "Not permitted"},
    ).status_code == 403
    assert client.post(
        _path(actors["other_organization"], f"announcements/{announcement_id}/publish"),
        headers=_headers(actors["manager"]),
    ).status_code == 403
    assert client.get(
        _path(actors["other_organization"], f"announcements/{announcement_id}"),
        headers=_headers(actors["outsider"]),
    ).status_code == 404

    resident_notifications = client.get(
        _path(org_id, "notifications"), headers=_headers(actors["resident"])
    ).json()["items"]
    notification_id = resident_notifications[0]["id"]
    assert all(
        item["destination"].startswith("/app/announcements/")
        for item in resident_notifications
    )
    with session_factory() as database:
        assert database.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_user_id == actors["inactive_user"]
            )
        ) == 0
    assert client.patch(
        _path(org_id, f"notifications/{notification_id}/read"),
        headers=_headers(actors["staff"]),
    ).status_code == 404
    assert client.get(
        _path(actors["other_organization"], "notifications/unread-count"),
        headers=_headers(actors["resident"]),
    ).status_code == 403
    assert client.get(
        _path(org_id, "notifications/unread-count"),
        headers=_headers(actors["resident"]),
    ).json()["unread_count"] == 2

    read = client.patch(
        _path(org_id, f"notifications/{notification_id}/read"),
        headers=_headers(actors["resident"]),
    )
    assert read.status_code == 200
    assert read.json()["read_at"] is not None
    assert client.patch(
        _path(org_id, f"notifications/{notification_id}/read"),
        headers=_headers(actors["resident"]),
    ).status_code == 200
    assert client.get(
        _path(org_id, "notifications/unread-count"),
        headers=_headers(actors["resident"]),
    ).json()["unread_count"] == 1
    assert client.post(
        _path(org_id, "notifications/read-all"),
        headers=_headers(actors["resident"]),
    ).json()["updated_count"] == 1
    assert client.get(
        _path(org_id, "notifications/unread-count"),
        headers=_headers(actors["staff"]),
    ).json()["unread_count"] == 2


def test_announcement_input_validation_and_safe_destination(
    client: TestClient, actors: dict[str, int]
) -> None:
    headers = _headers(actors["manager"])
    org_id = actors["organization"]
    for payload in (
        {"title": " ", "body": "body"},
        {"title": "Title", "body": "body", "audience": "EVERYONE"},
        {"title": "Title", "body": "body", "destination": "https://example.com"},
        {"title": "Title", "body": "body", "expires_at": "2030-01-01T10:00:00"},
    ):
        assert client.post(
            _path(org_id, "announcements"), headers=headers, json=payload
        ).status_code == 422


def test_maintenance_assignment_and_status_notify_in_same_workflow(
    client: TestClient,
    actors: dict[str, int],
    session_factory: sessionmaker[Session],
) -> None:
    org_id = actors["organization"]
    created = client.post(
        _path(org_id, "maintenance-requests"),
        headers=_headers(actors["resident"]),
        json={
            "title": "Leaking tap",
            "description": "Water is dripping from the tap.",
            "category": "PLUMBING",
        },
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    assert client.post(
        _path(org_id, f"maintenance-requests/{request_id}/assignments"),
        headers=_headers(actors["resident"]),
        json={"staff_membership_id": actors["staff_membership"]},
    ).status_code == 403
    assigned = client.post(
        _path(org_id, f"maintenance-requests/{request_id}/assignments"),
        headers=_headers(actors["manager"]),
        json={"staff_membership_id": actors["staff_membership"]},
    )
    assert assigned.status_code == 200, assigned.text
    started = client.post(
        _path(org_id, f"maintenance-requests/{request_id}/start"),
        headers=_headers(actors["staff"]),
    )
    assert started.status_code == 200, started.text

    with session_factory() as database:
        staff_notifications = database.scalars(
            select(Notification).where(
                Notification.recipient_user_id == actors["staff"],
                Notification.notification_type == "MAINTENANCE_ASSIGNED",
            )
        ).all()
        resident_notifications = database.scalars(
            select(Notification).where(
                Notification.recipient_user_id == actors["resident"],
                Notification.notification_type == "MAINTENANCE_STATUS",
            )
        ).all()
        assert len(staff_notifications) == 1
        assert staff_notifications[0].resource_id == request_id
        assert len(resident_notifications) == 2
        assert len({item.event_key for item in resident_notifications}) == 2


def test_booking_decision_and_resident_cancellation_notifications(
    client: TestClient,
    actors: dict[str, int],
    session_factory: sessionmaker[Session],
) -> None:
    local_start = datetime.now(ZoneInfo("UTC")).replace(
        second=0, microsecond=0
    ) + timedelta(days=3)
    start = local_start.replace(hour=10, minute=0)
    end = start + timedelta(hours=1)
    booking_response = client.post(
        _path(actors["organization"], f"spaces/{actors['room']}/bookings"),
        headers=_headers(actors["resident"]),
        json={
            "start_local": start.replace(tzinfo=None).isoformat(),
            "end_local": end.replace(tzinfo=None).isoformat(),
            "purpose": "Community meeting",
            "attendee_count": 4,
        },
    )
    assert booking_response.status_code == 201, booking_response.text
    booking_id = booking_response.json()["id"]
    confirmed = client.post(
        _path(actors["organization"], f"bookings/{booking_id}/confirm"),
        headers=_headers(actors["manager"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    cancelled = client.post(
        _path(actors["organization"], f"bookings/{booking_id}/cancel"),
        headers=_headers(actors["resident"]),
        json={"reason": "Plans changed"},
    )
    assert cancelled.status_code == 200, cancelled.text
    rejected_start = start + timedelta(days=2)
    rejected = client.post(
        _path(actors["organization"], f"spaces/{actors['room']}/bookings"),
        headers=_headers(actors["resident"]),
        json={
            "start_local": rejected_start.replace(tzinfo=None).isoformat(),
            "end_local": (rejected_start + timedelta(hours=1)).replace(tzinfo=None).isoformat(),
            "purpose": "Second community meeting",
            "attendee_count": 3,
        },
    )
    assert rejected.status_code == 201, rejected.text
    rejected_response = client.post(
        _path(actors["organization"], f"bookings/{rejected.json()['id']}/reject"),
        headers=_headers(actors["manager"]),
        json={"reason": "Space unavailable"},
    )
    assert rejected_response.status_code == 200, rejected_response.text

    with session_factory() as database:
        requester_notifications = database.scalars(
            select(Notification).where(
                Notification.recipient_user_id == actors["resident"],
                Notification.notification_type.in_(
                    ["BOOKING_CONFIRMED", "BOOKING_REJECTED"]
                ),
            )
        ).all()
        manager_notifications = database.scalars(
            select(Notification).where(
                Notification.recipient_user_id == actors["manager"],
                Notification.notification_type == "BOOKING_CANCELLED",
            )
        ).all()
        assert {item.notification_type for item in requester_notifications} == {
            "BOOKING_CONFIRMED",
            "BOOKING_REJECTED",
        }
        assert len(manager_notifications) == 1
        assert manager_notifications[0].resource_id == booking_id
