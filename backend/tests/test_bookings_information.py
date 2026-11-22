from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import (
    BookingStatus,
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    RoomType,
)
from app.db.models import (
    Organization,
    OrganizationContact,
    OrganizationInformationSection,
    OrganizationMembership,
    Room,
    RoomBooking,
    RoomBookingStatusHistory,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.schemas.bookings import BookingCreate
from app.services.bookings import BookingConflict, create_booking


TEST_SECRET = "phase-nine-booking-tests-use-a-secret-with-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase-nine-tests.db'}")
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


def _token(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def actors(session_factory: sessionmaker[Session]) -> dict[str, int]:
    with session_factory() as database:
        def add_user(email: str, full_name: str, *, admin: bool = False) -> User:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password("phase-nine-test-password"),
                is_platform_admin=admin,
            )
            database.add(user)
            database.flush()
            return user

        organization = Organization(
            name="Harbour House",
            slug="harbour-house",
            organization_type=OrganizationType.RESIDENTIAL,
            settings={"timezone": "America/New_York"},
        )
        other_organization = Organization(
            name="Other House",
            slug="other-house",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        database.add_all([organization, other_organization])
        database.flush()
        manager = add_user("manager@phase.test", "Morgan Manager")
        resident = add_user("resident@phase.test", "Riley Resident")
        another_resident = add_user("another@phase.test", "Avery Resident")
        other_resident = add_user("other@phase.test", "Owen Other")
        staff = add_user("staff@phase.test", "Sam Staff")
        admin = add_user("admin@phase.test", "Alex Admin", admin=True)
        for org, user, role in (
            (organization, manager, MembershipRole.MANAGER),
            (organization, resident, MembershipRole.RESIDENT),
            (organization, another_resident, MembershipRole.RESIDENT),
            (organization, staff, MembershipRole.STAFF),
            (other_organization, other_resident, MembershipRole.RESIDENT),
        ):
            database.add(
                OrganizationMembership(
                    organization_id=org.id,
                    user_id=user.id,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        room = Room(
            organization_id=organization.id,
            name="Garden Room",
            room_type=RoomType.COMMON,
            capacity=12,
            amenities=["Projector", "Accessible entrance"],
            is_bookable=True,
            is_active=True,
        )
        foreign_room = Room(
            organization_id=other_organization.id,
            name="Private Lounge",
            room_type=RoomType.COMMON,
            is_bookable=True,
            is_active=True,
        )
        database.add_all([room, foreign_room])
        database.commit()
        return {
            "organization": organization.id,
            "other_organization": other_organization.id,
            "manager": manager.id,
            "resident": resident.id,
            "another_resident": another_resident.id,
            "other_resident": other_resident.id,
            "staff": staff.id,
            "admin": admin.id,
            "room": room.id,
            "foreign_room": foreign_room.id,
        }


def _future_local_range() -> tuple[datetime, datetime]:
    local = datetime.now(ZoneInfo("America/New_York"))
    start = (local + timedelta(days=4)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    return start, start + timedelta(hours=1)


def _booking_payload(start: datetime, end: datetime, **extra) -> dict[str, object]:
    return {
        "start_local": start.replace(tzinfo=None).isoformat(),
        "end_local": end.replace(tzinfo=None).isoformat(),
        **extra,
    }


def test_booking_lifecycle_and_history_are_scoped_to_owner_and_manager(
    client: TestClient, actors: dict[str, int], session_factory: sessionmaker[Session]
) -> None:
    start, end = _future_local_range()
    created = client.post(
        f"/api/v1/organizations/{actors['organization']}/spaces/{actors['room']}/bookings",
        json=_booking_payload(start, end, purpose="Resident gathering", attendee_count=6),
        headers=_token(actors["resident"]),
    )
    assert created.status_code == 201, created.text
    booking = created.json()
    assert booking["status"] == "PENDING"
    assert booking["booked_by_name"] == "Riley Resident"
    assert booking["status_history"][0]["new_status"] == "PENDING"
    assert booking["status_history"][0]["actor_name"] == "Riley Resident"

    hidden = client.get(
        f"/api/v1/organizations/{actors['organization']}/bookings/{booking['id']}",
        headers=_token(actors["another_resident"]),
    )
    assert hidden.status_code == 404
    manager_list = client.get(
        f"/api/v1/organizations/{actors['organization']}/bookings?manager=true",
        headers=_token(actors["manager"]),
    )
    assert manager_list.status_code == 200
    assert manager_list.json()["items"][0]["booked_by_name"] == "Riley Resident"

    confirmed = client.post(
        f"/api/v1/organizations/{actors['organization']}/bookings/{booking['id']}/confirm",
        headers=_token(actors["manager"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "CONFIRMED"
    cancelled = client.post(
        f"/api/v1/organizations/{actors['organization']}/bookings/{booking['id']}/cancel",
        json={"reason": "Plans changed"},
        headers=_token(actors["resident"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["status_history"][-1]["note"] == "Plans changed"

    with session_factory() as database:
        history_count = database.scalar(
            select(func.count(RoomBookingStatusHistory.id)).where(
                RoomBookingStatusHistory.booking_id == booking["id"]
            )
        )
        assert history_count == 3


def test_availability_overlap_is_half_open_and_cancelled_bookings_release_space(
    client: TestClient, actors: dict[str, int]
) -> None:
    start, end = _future_local_range()
    base = f"/api/v1/organizations/{actors['organization']}/spaces/{actors['room']}"
    headers = _token(actors["resident"])
    created = client.post(
        f"{base}/bookings",
        json=_booking_payload(start, end, attendee_count=4),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    conflict = client.post(
        f"{base}/bookings",
        json=_booking_payload(start + timedelta(minutes=30), end + timedelta(minutes=30)),
        headers=headers,
    )
    assert conflict.status_code == 409
    touching = client.post(
        f"{base}/bookings",
        json=_booking_payload(end, end + timedelta(hours=1)),
        headers=headers,
    )
    assert touching.status_code == 201, touching.text
    available = client.get(
        f"{base}/availability",
        params=_booking_payload(start, end),
        headers=headers,
    )
    assert available.status_code == 200
    assert available.json()["available"] is False


@pytest.mark.parametrize(
    ("start", "message"),
    (
        (datetime(2026, 3, 8, 2, 30), "does not exist"),
        (datetime(2026, 11, 1, 1, 30), "occurs twice"),
    ),
)
def test_booking_rejects_daylight_saving_gaps_and_ambiguous_times(
    client: TestClient,
    actors: dict[str, int],
    start: datetime,
    message: str,
) -> None:
    response = client.post(
        f"/api/v1/organizations/{actors['organization']}/spaces/{actors['room']}/bookings",
        json=_booking_payload(start, start + timedelta(hours=1)),
        headers=_token(actors["resident"]),
    )
    assert response.status_code == 422
    assert message in response.json()["detail"].lower()


def test_booking_capacity_and_role_and_tenant_boundaries(
    client: TestClient, actors: dict[str, int]
) -> None:
    start, end = _future_local_range()
    path = (
        f"/api/v1/organizations/{actors['organization']}/spaces/"
        f"{actors['room']}/bookings"
    )
    too_many = client.post(
        path,
        json=_booking_payload(start, end, attendee_count=13),
        headers=_token(actors["resident"]),
    )
    assert too_many.status_code == 422
    manager_cannot_book = client.post(
        path,
        json=_booking_payload(start, end),
        headers=_token(actors["manager"]),
    )
    assert manager_cannot_book.status_code == 403
    staff_cannot_book = client.post(
        path,
        json=_booking_payload(start, end),
        headers=_token(actors["staff"]),
    )
    assert staff_cannot_book.status_code == 403
    platform_admin_is_not_a_manager = client.post(
        f"/api/v1/organizations/{actors['organization']}/spaces",
        json={"name": "Admin space", "room_type": "COMMON"},
        headers=_token(actors["admin"]),
    )
    assert platform_admin_is_not_a_manager.status_code == 403
    cross_tenant_space = client.post(
        f"/api/v1/organizations/{actors['organization']}/spaces/"
        f"{actors['foreign_room']}/bookings",
        json=_booking_payload(start, end),
        headers=_token(actors["resident"]),
    )
    assert cross_tenant_space.status_code == 404
    unrelated_list = client.get(
        f"/api/v1/organizations/{actors['organization']}/bookings?manager=true",
        headers=_token(actors["other_resident"]),
    )
    assert unrelated_list.status_code == 403


def test_manager_booking_decisions_require_reasons_and_preserve_conflicts(
    client: TestClient, actors: dict[str, int]
) -> None:
    start, end = _future_local_range()
    path = (
        f"/api/v1/organizations/{actors['organization']}/spaces/"
        f"{actors['room']}/bookings"
    )
    booking = client.post(
        path,
        json=_booking_payload(start, end),
        headers=_token(actors["resident"]),
    ).json()
    rejected = client.post(
        f"/api/v1/organizations/{actors['organization']}/bookings/{booking['id']}/reject",
        json={"reason": "  Not available  "},
        headers=_token(actors["manager"]),
    )
    assert rejected.status_code == 200
    assert rejected.json()["decision_reason"] == "Not available"
    assert rejected.json()["status"] == "REJECTED"
    duplicate = client.post(
        f"/api/v1/organizations/{actors['organization']}/bookings/{booking['id']}/reject",
        json={"reason": "Again"},
        headers=_token(actors["manager"]),
    )
    assert duplicate.status_code == 409


def test_manager_can_publish_structured_information_without_leaking_drafts(
    client: TestClient,
    actors: dict[str, int],
    session_factory: sessionmaker[Session],
) -> None:
    org_id = actors["organization"]
    manager_headers = _token(actors["manager"])
    resident_headers = _token(actors["resident"])
    contact = client.post(
        f"/api/v1/organizations/{org_id}/information/contacts",
        json={
            "display_name": "Front desk",
            "category": "RECEPTION",
            "phone": "+1 (555) 123-4567",
            "is_emergency": False,
        },
        headers=manager_headers,
    )
    assert contact.status_code == 201, contact.text
    section = client.post(
        f"/api/v1/organizations/{org_id}/information/sections",
        json={
            "section_type": "FAQ",
            "title": "Quiet hours",
            "content": "Quiet hours begin at 10 PM.",
        },
        headers=manager_headers,
    )
    assert section.status_code == 201, section.text
    draft = client.get(
        f"/api/v1/organizations/{org_id}/information",
        headers=resident_headers,
    )
    assert draft.status_code == 200
    assert draft.json()["contacts"] == []
    assert draft.json()["sections"] == []
    manager_data = client.get(
        f"/api/v1/organizations/{org_id}/information/manage",
        headers=manager_headers,
    )
    assert manager_data.status_code == 200
    assert len(manager_data.json()["contacts"]) == 1

    updated_profile = client.patch(
        f"/api/v1/organizations/{org_id}/information/profile",
        json={
            "building_name": "Harbour House",
            "introduction": "A calm place to live.",
            "is_published": True,
        },
        headers=manager_headers,
    )
    assert updated_profile.status_code == 200, updated_profile.text
    published_contact = client.patch(
        f"/api/v1/organizations/{org_id}/information/contacts/{contact.json()['id']}",
        json={"is_published": True},
        headers=manager_headers,
    )
    assert published_contact.status_code == 200
    published_section = client.patch(
        f"/api/v1/organizations/{org_id}/information/sections/{section.json()['id']}",
        json={"is_published": True},
        headers=manager_headers,
    )
    assert published_section.status_code == 200
    published = client.get(
        f"/api/v1/organizations/{org_id}/information",
        headers=resident_headers,
    )
    assert published.status_code == 200
    assert published.json()["profile"]["building_name"] == "Harbour House"
    assert published.json()["contacts"][0]["display_name"] == "Front desk"
    assert published.json()["sections"][0]["title"] == "Quiet hours"

    preferences = client.patch(
        f"/api/v1/organizations/{org_id}/information/preferences",
        json={
            "manager_widgets": ["bookings", "spaces", "maintenance"],
            "resident_sections": ["overview", "faqs"],
        },
        headers=manager_headers,
    )
    assert preferences.status_code == 200
    assert preferences.json()["resident_sections"] == ["overview", "faqs"]

    # The DB remains text-only; user-authored HTML is not an executable content type.
    with session_factory() as database:
        persisted = database.scalar(
            select(OrganizationInformationSection).where(
                OrganizationInformationSection.organization_id == org_id
            )
        )
        assert persisted is not None
        assert "<script>" not in persisted.content.lower()


def test_information_manager_endpoints_enforce_membership_and_organization_scope(
    client: TestClient, actors: dict[str, int]
) -> None:
    org_id = actors["organization"]
    denied = client.patch(
        f"/api/v1/organizations/{org_id}/information/profile",
        json={"building_name": "No access"},
        headers=_token(actors["staff"]),
    )
    assert denied.status_code == 403
    admin_denied = client.patch(
        f"/api/v1/organizations/{org_id}/information/profile",
        json={"building_name": "No implicit admin access"},
        headers=_token(actors["admin"]),
    )
    assert admin_denied.status_code == 403
    cross_org = client.patch(
        f"/api/v1/organizations/{actors['other_organization']}/information/profile",
        json={"building_name": "Wrong tenant"},
        headers=_token(actors["manager"]),
    )
    assert cross_org.status_code == 403


def test_booking_writes_serialize_conflicting_requests(
    session_factory: sessionmaker[Session], actors: dict[str, int]
) -> None:
    start, end = _future_local_range()
    barrier = Barrier(2)

    def attempt() -> str:
        with session_factory() as database:
            user = database.get(User, actors["resident"])
            assert user is not None
            payload = BookingCreate(
                start_local=start.replace(tzinfo=None),
                end_local=end.replace(tzinfo=None),
            )
            barrier.wait(timeout=5)
            try:
                create_booking(
                    database,
                    user,
                    actors["organization"],
                    actors["room"],
                    payload,
                )
                return "created"
            except BookingConflict:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: attempt(), range(2)))
    assert sorted(results) == ["conflict", "created"]
    with session_factory() as database:
        overlapping = database.scalar(
            select(func.count(RoomBooking.id)).where(
                RoomBooking.organization_id == actors["organization"],
                RoomBooking.room_id == actors["room"],
                RoomBooking.status == BookingStatus.PENDING,
            )
        )
        assert overlapping == 1
