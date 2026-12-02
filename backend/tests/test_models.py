from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.enums import (
    AssetStatus,
    BookingStatus,
    MembershipRole,
    OrganizationType,
    Priority,
    QRTargetType,
    RequestStatus,
    RoomType,
)
from app.db.models import (
    Announcement,
    Asset,
    AuditLog,
    FileMetadata,
    MaintenanceAssignment,
    MaintenanceRequest,
    Notification,
    Organization,
    OrganizationMembership,
    QRReference,
    Room,
    RoomBooking,
    User,
    WorkNote,
)
from app.db.session import build_engine, get_db


@pytest.fixture
def engine(tmp_path):
    database_engine = build_engine(f"sqlite:///{tmp_path / 'models.db'}")
    Base.metadata.create_all(database_engine)
    try:
        yield database_engine
    finally:
        database_engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as database:
        yield database


def make_organization(name: str, slug: str) -> Organization:
    return Organization(
        name=name, slug=slug, organization_type=OrganizationType.HOSTEL
    )


def make_user(email: str, name: str = "Test User") -> User:
    return User(email=email, password_hash="not-a-real-secret", full_name=name)


def add_membership(
    session: Session,
    organization: Organization,
    user: User,
    role: MembershipRole = MembershipRole.RESIDENT,
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization=organization, user=user, role=role
    )
    session.add(membership)
    session.flush()
    return membership


def test_models_import_and_sqlite_foreign_keys_are_enabled(engine) -> None:
    assert len(Base.metadata.tables) == 45  # v2: support access (2), membership_scopes, teams (3), join codes + requests; stored_files
    with engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
    with engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1


def test_sqlite_database_directory_is_created_for_file_url(tmp_path) -> None:
    database_path = tmp_path / "nested" / "local" / "harbour.db"
    database_engine = build_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        with database_engine.connect() as connection:
            assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        assert database_path.parent.is_dir()
    finally:
        database_engine.dispose()


def test_database_dependency_closes_session_even_when_request_raises(monkeypatch) -> None:
    class TrackingSession:
        closed = False

        def close(self) -> None:
            self.closed = True

    tracked = TrackingSession()
    monkeypatch.setattr("app.db.session.SessionLocal", lambda: tracked)
    dependency = get_db()
    assert next(dependency) is tracked
    with pytest.raises(RuntimeError, match="route failed"):
        dependency.throw(RuntimeError("route failed"))
    assert tracked.closed


def test_organization_slug_is_normalized_and_unique(session: Session) -> None:
    session.add(make_organization("North House", " North-House "))
    session.commit()
    assert session.query(Organization).one().slug == "north-house"

    session.add(make_organization("Duplicate", "NORTH-HOUSE"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_user_email_is_normalized_and_unique_even_for_direct_sql(session: Session) -> None:
    session.add(make_user("  Resident@Example.com "))
    session.commit()
    assert session.query(User).one().email == "resident@example.com"

    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO users (email, password_hash, full_name, is_active) "
                "VALUES ('RESIDENT@EXAMPLE.COM', 'x', 'Duplicate', 1)"
            )
        )
        session.commit()
    session.rollback()


def test_memberships_are_unique_per_org_but_users_can_join_multiple_orgs(
    session: Session,
) -> None:
    first = make_organization("First", "first")
    second = make_organization("Second", "second")
    user = make_user("person@example.com")
    session.add_all([first, second, user])
    session.flush()

    add_membership(session, first, user)
    add_membership(session, second, user, MembershipRole.STAFF)
    session.commit()
    assert session.query(OrganizationMembership).count() == 2

    session.add(
        OrganizationMembership(
            organization=first, user=user, role=MembershipRole.MANAGER
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_membership_database_enum_excludes_platform_admin(session: Session) -> None:
    organization = make_organization("North House", "north")
    user = make_user("person@example.com")
    session.add_all([organization, user])
    session.flush()

    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO organization_memberships "
                "(organization_id, user_id, role, status) "
                "VALUES (:org_id, :user_id, 'ADMIN', 'ACTIVE')"
            ),
            {"org_id": organization.id, "user_id": user.id},
        )
        session.commit()
    session.rollback()


def test_nonexistent_foreign_keys_are_rejected(session: Session) -> None:
    session.add(
        OrganizationMembership(
            organization_id=999,
            user_id=888,
            role=MembershipRole.RESIDENT,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_asset_cannot_reference_room_in_another_organization(session: Session) -> None:
    first = make_organization("First", "first")
    second = make_organization("Second", "second")
    session.add_all([first, second])
    session.flush()
    room = Room(
        organization_id=second.id,
        name="Shared space",
        room_type=RoomType.STUDY,
        capacity=8,
    )
    session.add(room)
    session.flush()
    session.add(
        Asset(
            organization_id=first.id,
            room_id=room.id,
            name="Water dispenser",
            asset_type="Appliance",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


@pytest.mark.parametrize("reference", ["room", "asset", "creator"])
def test_maintenance_request_cannot_cross_organization(
    session: Session, reference: str
) -> None:
    first = make_organization("First", "first")
    second = make_organization("Second", "second")
    first_user = make_user("first@example.com")
    second_user = make_user("second@example.com")
    session.add_all([first, second, first_user, second_user])
    session.flush()
    add_membership(session, first, first_user)
    add_membership(session, second, second_user)
    room = Room(
        organization_id=second.id,
        name="Room B",
        room_type=RoomType.ACCOMMODATION,
        capacity=2,
    )
    asset = Asset(
        organization_id=second.id,
        name="Fan B",
        asset_type="Fan",
    )
    session.add_all([room, asset])
    session.flush()

    request = MaintenanceRequest(
        organization_id=first.id,
        created_by=second_user.id if reference == "creator" else first_user.id,
        room_id=room.id if reference == "room" else None,
        asset_id=asset.id if reference == "asset" else None,
        title="Test issue",
        description="Testing organization constraints",
        category="Fixture",
    )
    session.add(request)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_assignment_cannot_use_membership_from_another_organization(
    session: Session,
) -> None:
    first = make_organization("First", "first")
    second = make_organization("Second", "second")
    resident = make_user("resident@example.com")
    manager = make_user("manager@example.com")
    outside_staff = make_user("staff@example.com")
    session.add_all([first, second, resident, manager, outside_staff])
    session.flush()
    add_membership(session, first, resident)
    add_membership(session, first, manager, MembershipRole.MANAGER)
    outside_membership = add_membership(
        session, second, outside_staff, MembershipRole.STAFF
    )
    request = MaintenanceRequest(
        organization_id=first.id,
        created_by=resident.id,
        title="Broken fan",
        description="The fan is not working.",
        category="Appliance",
        status=RequestStatus.ASSIGNED,
        priority=Priority.HIGH,
    )
    session.add(request)
    session.flush()
    session.add(
        MaintenanceAssignment(
            organization_id=first.id,
            maintenance_request_id=request.id,
            assigned_staff_membership_id=outside_membership.id,
            assigned_by_user_id=manager.id,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_booking_cannot_reference_room_from_another_organization(session: Session) -> None:
    first = make_organization("First", "first")
    second = make_organization("Second", "second")
    user = make_user("resident@example.com")
    session.add_all([first, second, user])
    session.flush()
    add_membership(session, first, user)
    room = Room(organization_id=second.id, name="Study", room_type=RoomType.STUDY)
    session.add(room)
    session.flush()
    now = datetime.now(UTC)
    session.add(
        RoomBooking(
            organization_id=first.id,
            room_id=room.id,
            booked_by_user_id=user.id,
            start_at=now,
            end_at=now + timedelta(hours=1),
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


@pytest.mark.parametrize(
    "start_offset,end_offset",
    [
        (60, 0),
    ],
)
def test_room_and_booking_checks_reject_invalid_values(
    session: Session,
    start_offset: int,
    end_offset: int,
) -> None:
    organization = make_organization("North House", "north")
    user = make_user("resident@example.com")
    session.add_all([organization, user])
    session.flush()
    add_membership(session, organization, user)
    room = Room(
        organization_id=organization.id,
        name="Study",
        room_type=RoomType.STUDY,
        is_bookable=True,
    )
    session.add(room)
    session.flush()
    now = datetime.now(UTC)
    session.add(
        RoomBooking(
            organization_id=organization.id,
            room_id=room.id,
            booked_by_user_id=user.id,
            start_at=now + timedelta(minutes=start_offset),
            end_at=now + timedelta(minutes=end_offset),
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_booking_attendee_database_check_rejects_nonpositive_count(
    session: Session,
) -> None:
    organization = make_organization("North House", "north")
    user = make_user("resident@example.com")
    session.add_all([organization, user])
    session.flush()
    add_membership(session, organization, user)
    room = Room(
        organization_id=organization.id,
        name="Study",
        room_type=RoomType.STUDY,
        is_bookable=True,
    )
    session.add(room)
    session.flush()
    now = datetime.now(UTC).replace(microsecond=0)
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO room_bookings "
                "(organization_id, room_id, booked_by_user_id, start_at, end_at, "
                "attendee_count, status) "
                "VALUES (:org_id, :room_id, :user_id, :start_at, :end_at, 0, 'PENDING')"
            ),
            {
                "org_id": organization.id,
                "room_id": room.id,
                "user_id": user.id,
                "start_at": now.isoformat(),
                "end_at": (now + timedelta(hours=1)).isoformat(),
            },
        )
        session.commit()
    session.rollback()


def test_room_capacity_database_check_rejects_nonpositive_values(
    session: Session,
) -> None:
    organization = make_organization("North House", "north")
    session.add(organization)
    session.flush()
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO rooms "
                "(organization_id, name, room_type, capacity, amenities, "
                "is_bookable, is_active) "
                "VALUES (:org_id, 'Study', 'STUDY', 0, '[]', 1, 1)"
            ),
            {"org_id": organization.id},
        )
        session.commit()
    session.rollback()


def test_accommodation_room_requires_positive_integer_capacity(
    session: Session,
) -> None:
    organization = make_organization("North House", "north")
    session.add(organization)
    session.flush()
    session.add(
        Room(
            organization_id=organization.id,
            name="Dormitory",
            room_type=RoomType.ACCOMMODATION,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_capacity_and_attendee_count_reject_non_integer_values() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        Room(
            organization_id=1,
            name="Study",
            room_type=RoomType.STUDY,
            capacity=1.5,
        )
    with pytest.raises(ValueError, match="positive integer"):
        Room(
            organization_id=1,
            name="Study",
            room_type=RoomType.STUDY,
            capacity=0,
        )
    with pytest.raises(ValueError, match="positive integer"):
        RoomBooking(
            organization_id=1,
            room_id=1,
            booked_by_user_id=1,
            start_at=datetime.now(UTC),
            end_at=datetime.now(UTC) + timedelta(hours=1),
            attendee_count=1.5,
        )
    with pytest.raises(ValueError, match="positive integer"):
        RoomBooking(
            organization_id=1,
            room_id=1,
            booked_by_user_id=1,
            start_at=datetime.now(UTC),
            end_at=datetime.now(UTC) + timedelta(hours=1),
            attendee_count=0,
        )


def test_invalid_enum_values_are_rejected_by_database(session: Session) -> None:
    organization = make_organization("North House", "north")
    session.add(organization)
    session.flush()
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO rooms "
                "(organization_id, name, room_type, amenities, is_bookable, is_active) "
                "VALUES (:org_id, 'Invalid', 'UNKNOWN', '[]', 0, 1)"
            ),
            {"org_id": organization.id},
        )
        session.commit()
    session.rollback()


def test_valid_domain_relationships_and_utc_timestamps(session: Session) -> None:
    organization = make_organization("North House", "north")
    resident = make_user("resident@example.com")
    staff = make_user("staff@example.com")
    manager = make_user("manager@example.com")
    session.add_all([organization, resident, staff, manager])
    session.flush()
    add_membership(session, organization, resident)
    staff_membership = add_membership(session, organization, staff, MembershipRole.STAFF)
    add_membership(session, organization, manager, MembershipRole.MANAGER)
    room = Room(
        organization_id=organization.id,
        name="Study room",
        room_type=RoomType.STUDY,
        capacity=12,
        amenities=["whiteboard", "projector"],
        is_bookable=True,
    )
    session.add(room)
    session.flush()
    asset = Asset(
        organization_id=organization.id,
        room_id=room.id,
        name="Ceiling fan",
        asset_type="Fan",
        asset_status=AssetStatus.ACTIVE,
    )
    request = MaintenanceRequest(
        organization_id=organization.id,
        created_by=resident.id,
        room_id=room.id,
        title="Fan is noisy",
        description="The fan makes a loud noise.",
        category="Appliance",
        priority=Priority.MEDIUM,
        status=RequestStatus.ASSIGNED,
    )
    session.add_all([asset, request])
    session.flush()
    request.asset_id = asset.id
    assignment = MaintenanceAssignment(
        organization_id=organization.id,
        maintenance_request_id=request.id,
        assigned_staff_membership_id=staff_membership.id,
        assigned_by_user_id=manager.id,
    )
    now = datetime.now(UTC)
    booking = RoomBooking(
        organization_id=organization.id,
        room_id=room.id,
        booked_by_user_id=resident.id,
        start_at=now,
        end_at=now + timedelta(hours=1),
        attendee_count=6,
        status=BookingStatus.CONFIRMED,
    )
    note = WorkNote(
        organization_id=organization.id,
        maintenance_request_id=request.id,
        author_user_id=staff.id,
        note="Checked the fan mounting.",
    )
    notification = Notification(
        organization_id=organization.id,
        recipient_user_id=resident.id,
        notification_type="REQUEST_UPDATE",
        title="Request assigned",
        message="A staff member has been assigned.",
    )
    announcement = Announcement(
        organization_id=organization.id,
        created_by_user_id=manager.id,
        title="Quiet hours",
        body="Please observe quiet hours.",
    )
    audit = AuditLog(
        organization_id=organization.id,
        actor_user_id=manager.id,
        action="ANNOUNCEMENT_CREATED",
        entity_type="announcement",
        entity_id="1",
        details={"source": "test"},
    )
    metadata = FileMetadata(
        organization_id=organization.id,
        uploaded_by_user_id=staff.id,
        storage_key="generated/test-key",
        original_filename="fan.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    qr_reference = QRReference(
        organization_id=organization.id,
        target_type=QRTargetType.ROOM,
        target_id=room.id,
        token_hash="a" * 64,
        created_by_user_id=manager.id,
    )
    session.add_all(
        [assignment, booking, note, notification, announcement, audit, metadata, qr_reference]
    )
    session.commit()

    assert request.creator.email == "resident@example.com"
    assert request.room.name == "Study room"
    assert request.asset.name == "Ceiling fan"
    assert request.assignments[0].staff_membership.user.email == "staff@example.com"
    assert request.work_notes[0].author.email == "staff@example.com"
    assert booking.room.name == "Study room"
    assert notification.read_at is None
    assert announcement.published_at is None
    assert booking.start_at.utcoffset() == timedelta(0)
    assert request.created_at.utcoffset() == timedelta(0)


def test_naive_datetime_values_are_rejected(session: Session) -> None:
    organization = make_organization("North House", "north")
    user = make_user("resident@example.com")
    session.add_all([organization, user])
    session.flush()
    add_membership(session, organization, user)
    room = Room(
        organization_id=organization.id,
        name="Study",
        room_type=RoomType.STUDY,
        is_bookable=True,
    )
    session.add(room)
    session.flush()
    session.add(
        RoomBooking(
            organization_id=organization.id,
            room_id=room.id,
            booked_by_user_id=user.id,
            start_at=datetime(2030, 1, 1),
            end_at=datetime(2030, 1, 1, 1),
        )
    )
    with pytest.raises(StatementError, match="timezone-aware"):
        session.commit()
    session.rollback()
