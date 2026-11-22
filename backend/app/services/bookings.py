from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload
from pydantic import ValidationError

from app.core.scopes import scope_for
from app.db.enums import MANAGEMENT_ROLES, BookingStatus, MembershipRole, MembershipStatus
from app.db.models import (
    Building,
    Floor,
    Organization,
    OrganizationMembership,
    Room,
    RoomBooking,
    RoomBookingStatusHistory,
    User,
)
from app.services.announcements import notify_booking_status
from app.schemas.bookings import (
    BookingCancelRequest,
    BookingCreate,
    BookingDecision,
    SpaceCreate,
    SpacePatch,
)
from app.schemas.organization import OrganizationSettings


class BookingNotFound(Exception):
    pass


class BookingForbidden(Exception):
    pass


class BookingConflict(Exception):
    pass


class BookingInvalid(Exception):
    pass


def _organization_timezone(organization: Organization) -> ZoneInfo:
    try:
        settings = OrganizationSettings.model_validate(organization.settings)
        return ZoneInfo(settings.timezone)
    except (ValidationError, ZoneInfoNotFoundError, ValueError) as exc:
        raise BookingInvalid("Organization timezone settings are invalid") from exc


def _active_membership(
    database: Session,
    organization_id: int,
    current_user: User,
    roles: tuple[MembershipRole, ...] | None = None,
) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership)
        .join(Organization)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
            OrganizationMembership.role.in_(roles)
            if roles
            else True,
        )
    )
    if membership is None:
        raise BookingForbidden
    return membership


def _scoped_rooms_condition(database: Session, membership: OrganizationMembership, organization_id: int):
    """v2 stage 3: bookings a manager handles are those for spaces in their area."""
    scope = scope_for(database, membership)
    if scope.whole_organization:
        return True
    return RoomBooking.room_id.in_(
        select(Room.id).where(Room.organization_id == organization_id, scope.room_condition())
    )


def _organization(database: Session, organization_id: int) -> Organization:
    organization = database.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise BookingNotFound
    return organization


def _begin_serialized_write(database: Session, room_id: int | None = None) -> None:
    if database.get_bind().dialect.name == "sqlite":
        try:
            database.connection().exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            database.rollback()
            raise BookingConflict(
                "Another booking update is in progress. Please retry."
            ) from exc
    elif room_id is not None:
        locked_room = database.scalar(
            select(Room.id).where(Room.id == room_id).with_for_update()
        )
        if locked_room is None:
            raise BookingNotFound


def _local_to_utc(local_value: datetime, timezone: ZoneInfo) -> datetime:
    if local_value.tzinfo is not None:
        raise BookingInvalid("Use the organization's local time without a UTC offset")
    if local_value.second or local_value.microsecond:
        raise BookingInvalid("Bookings use whole-minute start and end times")
    possible_instants: set[datetime] = set()
    for fold in (0, 1):
        candidate = local_value.replace(tzinfo=timezone, fold=fold)
        utc_value = candidate.astimezone(UTC)
        if utc_value.astimezone(timezone).replace(tzinfo=None) == local_value:
            possible_instants.add(utc_value)
    if not possible_instants:
        raise BookingInvalid(
            "That local time does not exist because of a daylight-saving clock change"
        )
    if len(possible_instants) > 1:
        raise BookingInvalid(
            "That local time occurs twice because of a daylight-saving clock change"
        )
    return next(iter(possible_instants))


def _blocking_booking_query(
    organization_id: int,
    room_id: int,
    start_at: datetime,
    end_at: datetime,
    *,
    exclude_booking_id: int | None = None,
):
    query = select(RoomBooking.id).where(
        RoomBooking.organization_id == organization_id,
        RoomBooking.room_id == room_id,
        RoomBooking.status.in_((BookingStatus.PENDING, BookingStatus.CONFIRMED)),
        RoomBooking.start_at < end_at,
        RoomBooking.end_at > start_at,
    )
    if exclude_booking_id is not None:
        query = query.where(RoomBooking.id != exclude_booking_id)
    return query


def _require_room(
    database: Session,
    organization_id: int,
    room_id: int,
    *,
    require_bookable: bool = True,
) -> Room:
    room = database.scalar(
        select(Room).where(
            Room.organization_id == organization_id,
            Room.id == room_id,
            Room.is_active.is_(True),
            Room.is_bookable.is_(True) if require_bookable else True,
        )
    )
    if room is None:
        raise BookingNotFound
    return room


def _set_status(
    database: Session,
    booking: RoomBooking,
    current_user: User,
    status: BookingStatus,
    note: str | None,
) -> RoomBooking:
    previous_status = booking.status
    booking.status = status
    booking.reviewed_by_user_id = current_user.id
    booking.reviewed_at = datetime.now(UTC)
    booking.decision_reason = note
    history = RoomBookingStatusHistory(
        organization_id=booking.organization_id,
        booking_id=booking.id,
        previous_status=previous_status,
        new_status=status,
        actor_user_id=current_user.id,
        note=note,
    )
    booking.history.append(history)
    database.add(history)
    return booking


def _persist(database: Session) -> None:
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise BookingConflict(
            "The booking could not be saved because its availability changed."
        ) from exc
    except OperationalError as exc:
        database.rollback()
        raise BookingConflict(
            "The booking could not be saved because the database is busy."
        ) from exc


def list_spaces(
    database: Session,
    current_user: User,
    organization_id: int,
    *,
    limit: int,
    offset: int,
    search: str | None,
    room_type,
    manager: bool = False,
    bookable_only: bool = False,
) -> tuple[list[Room], int, str]:
    membership = _active_membership(
        database,
        organization_id,
        current_user,
        tuple(MANAGEMENT_ROLES) if manager else None,
    )
    organization = _organization(database, organization_id)
    timezone_name = _organization_timezone(organization).key
    filters = [Room.organization_id == organization_id]
    if manager:
        # v2 stage 3: managers manage only spaces inside their working area.
        filters.append(scope_for(database, membership).room_condition())
    if not manager:
        # Active spaces are visible to every active member; bookability only
        # controls whether a booking can be requested, not whether it is listed.
        filters.append(Room.is_active.is_(True))
    if bookable_only:
        filters.append(Room.is_bookable.is_(True))
    if search:
        filters.append(Room.name.ilike(f"%{search.strip()}%"))
    if room_type is not None:
        filters.append(Room.room_type == room_type)
    total = int(database.scalar(select(func.count(Room.id)).where(*filters)) or 0)
    rooms = list(
        database.scalars(
            select(Room)
            .where(*filters)
            .order_by(Room.name, Room.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return rooms, total, timezone_name


def _resolve_location(
    database: Session,
    organization_id: int,
    building_id: int | None,
    floor_id: int | None,
) -> tuple[int | None, int | None, int | None]:
    """Validate a room's building/floor and return (building_id, block_id, floor_id)."""
    if floor_id is not None:
        floor = database.scalar(
            select(Floor).where(
                Floor.id == floor_id,
                Floor.organization_id == organization_id,
                Floor.is_active.is_(True),
            )
        )
        if floor is None:
            raise BookingInvalid("Choose an active floor in this organization")
        if building_id is not None and floor.building_id != building_id:
            raise BookingInvalid("That floor belongs to a different building")
        building_id = floor.building_id
        block_id = floor.block_id
    else:
        block_id = None
    if building_id is not None:
        building = database.scalar(
            select(Building).where(
                Building.id == building_id,
                Building.organization_id == organization_id,
                Building.is_active.is_(True),
            )
        )
        if building is None:
            raise BookingInvalid("Choose an active building in this organization")
    return building_id, block_id, floor_id


def create_space(
    database: Session,
    current_user: User,
    organization_id: int,
    request: SpaceCreate,
) -> Room:
    _begin_serialized_write(database)
    try:
        membership = _active_membership(
            database, organization_id, current_user, tuple(MANAGEMENT_ROLES)
        )
        _organization(database, organization_id)
        if request.room_type.value == "ACCOMMODATION" and request.capacity is None:
            raise BookingInvalid("Accommodation spaces require a capacity")
        room = Room(
            organization_id=organization_id,
            name=request.name,
            room_type=request.room_type,
            description=request.description,
            capacity=request.capacity,
            amenities=request.amenities,
            is_bookable=request.is_bookable,
            is_active=request.is_active,
        )
        room.building_id, room.block_id, room.floor_id = _resolve_location(
            database, organization_id, request.building_id, request.floor_id
        )
        if not scope_for(database, membership).covers_location(room.building_id, room.floor_id):
            raise BookingForbidden
        database.add(room)
        _persist(database)
        database.refresh(room)
        return room
    except Exception:
        database.rollback()
        raise


def update_space(
    database: Session,
    current_user: User,
    organization_id: int,
    room_id: int,
    request: SpacePatch,
) -> Room:
    _begin_serialized_write(database, room_id)
    try:
        membership = _active_membership(
            database, organization_id, current_user, tuple(MANAGEMENT_ROLES)
        )
        _organization(database, organization_id)
        room = database.scalar(
            select(Room).where(
                Room.id == room_id, Room.organization_id == organization_id
            )
        )
        if room is None:
            raise BookingNotFound
        manager_scope = scope_for(database, membership)
        if not manager_scope.covers_room(room):
            raise BookingNotFound
        updates = request.model_dump(exclude_unset=True)
        proposed_type = updates.get("room_type", room.room_type)
        proposed_capacity = updates.get("capacity", room.capacity)
        if proposed_type.value == "ACCOMMODATION" and proposed_capacity is None:
            raise BookingInvalid("Accommodation spaces require a capacity")
        if proposed_capacity is not None and proposed_capacity != room.capacity:
            oversized_booking = database.scalar(
                select(RoomBooking.id)
                .where(
                    RoomBooking.organization_id == organization_id,
                    RoomBooking.room_id == room_id,
                    RoomBooking.status.in_(
                        (BookingStatus.PENDING, BookingStatus.CONFIRMED)
                    ),
                    RoomBooking.end_at > datetime.now(UTC),
                    RoomBooking.attendee_count > proposed_capacity,
                )
                .limit(1)
            )
            if oversized_booking is not None:
                raise BookingConflict(
                    "Capacity cannot be reduced below an active booking's attendee count."
                )
        location_changed = "building_id" in updates or "floor_id" in updates
        new_building = updates.pop("building_id", room.building_id)
        new_floor = updates.pop("floor_id", room.floor_id)
        if location_changed:
            # Moving to another building drops a floor that belongs elsewhere.
            if "building_id" in request.model_fields_set and "floor_id" not in request.model_fields_set:
                new_floor = None
            room.building_id, room.block_id, room.floor_id = _resolve_location(
                database, organization_id, new_building, new_floor
            )
            if not manager_scope.covers_location(room.building_id, room.floor_id):
                raise BookingForbidden
        for field, value in updates.items():
            setattr(room, field, value)
        _persist(database)
        database.refresh(room)
        return room
    except Exception:
        database.rollback()
        raise


def check_availability(
    database: Session,
    current_user: User,
    organization_id: int,
    room_id: int,
    start_local: datetime,
    end_local: datetime,
) -> tuple[bool, str]:
    _active_membership(database, organization_id, current_user)
    organization = _organization(database, organization_id)
    timezone = _organization_timezone(organization)
    room = _require_room(database, organization_id, room_id)
    start_at = _local_to_utc(start_local, timezone)
    end_at = _local_to_utc(end_local, timezone)
    if end_at <= start_at:
        raise BookingInvalid("End time must be later than start time")
    if start_at <= datetime.now(UTC):
        raise BookingInvalid("Bookings must start in the future")
    available = (
        database.scalar(_blocking_booking_query(organization_id, room.id, start_at, end_at))
        is None
    )
    return available, timezone.key


def create_booking(
    database: Session,
    current_user: User,
    organization_id: int,
    room_id: int,
    request: BookingCreate,
) -> RoomBooking:
    _begin_serialized_write(database, room_id)
    try:
        _active_membership(
            database, organization_id, current_user, (MembershipRole.RESIDENT,)
        )
        organization = _organization(database, organization_id)
        timezone = _organization_timezone(organization)
        room = _require_room(database, organization_id, room_id)
        start_at = _local_to_utc(request.start_local, timezone)
        end_at = _local_to_utc(request.end_local, timezone)
        now = datetime.now(UTC)
        if end_at <= start_at:
            raise BookingInvalid("End time must be later than start time")
        if start_at <= now:
            raise BookingInvalid("Bookings must start in the future")
        if room.capacity is not None and request.attendee_count is not None:
            if request.attendee_count > room.capacity:
                raise BookingInvalid("Attendee count exceeds this space's capacity")
        if database.scalar(
            _blocking_booking_query(organization_id, room_id, start_at, end_at)
        ) is not None:
            raise BookingConflict("This space is already booked for that time.")
        booking = RoomBooking(
            organization_id=organization_id,
            room_id=room_id,
            booked_by_user_id=current_user.id,
            start_at=start_at,
            end_at=end_at,
            purpose=request.purpose,
            attendee_count=request.attendee_count,
            status=BookingStatus.PENDING,
        )
        database.add(booking)
        database.flush()
        database.add(
            RoomBookingStatusHistory(
                organization_id=organization_id,
                booking_id=booking.id,
                previous_status=None,
                new_status=BookingStatus.PENDING,
                actor_user_id=current_user.id,
                note="Booking requested",
            )
        )
        _persist(database)
        return booking
    except Exception:
        database.rollback()
        raise


def list_bookings(
    database: Session,
    current_user: User,
    organization_id: int,
    *,
    limit: int,
    offset: int,
    manager: bool,
    status: BookingStatus | None,
    room_id: int | None,
    start_at: datetime | None,
    end_at: datetime | None,
) -> tuple[list[RoomBooking], int, str]:
    membership = _active_membership(
        database,
        organization_id,
        current_user,
        tuple(MANAGEMENT_ROLES) if manager else (MembershipRole.RESIDENT,),
    )
    organization = _organization(database, organization_id)
    timezone_name = _organization_timezone(organization).key
    filters = [RoomBooking.organization_id == organization_id]
    if membership.role == MembershipRole.RESIDENT:
        filters.append(RoomBooking.booked_by_user_id == current_user.id)
    else:
        filters.append(_scoped_rooms_condition(database, membership, organization_id))
    if status is not None:
        filters.append(RoomBooking.status == status)
    if room_id is not None:
        filters.append(RoomBooking.room_id == room_id)
    if start_at is not None:
        filters.append(RoomBooking.end_at > start_at)
    if end_at is not None:
        filters.append(RoomBooking.start_at < end_at)
    total = int(
        database.scalar(select(func.count(RoomBooking.id)).where(*filters)) or 0
    )
    bookings = list(
        database.scalars(
            select(RoomBooking)
            .options(
                selectinload(RoomBooking.room),
                selectinload(RoomBooking.booked_by),
                selectinload(RoomBooking.history).selectinload(
                    RoomBookingStatusHistory.actor
                ),
            )
            .where(*filters)
            .order_by(RoomBooking.start_at.desc(), RoomBooking.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return bookings, total, timezone_name


def get_booking(
    database: Session,
    current_user: User,
    organization_id: int,
    booking_id: int,
    *,
    manager: bool,
) -> tuple[RoomBooking, str]:
    membership = _active_membership(
        database,
        organization_id,
        current_user,
        tuple(MANAGEMENT_ROLES) if manager else (MembershipRole.RESIDENT,),
    )
    organization = _organization(database, organization_id)
    query = (
        select(RoomBooking)
        .options(
            selectinload(RoomBooking.room),
            selectinload(RoomBooking.booked_by),
            selectinload(RoomBooking.history).selectinload(
                RoomBookingStatusHistory.actor
            ),
        )
        .where(
            RoomBooking.organization_id == organization_id,
            RoomBooking.id == booking_id,
        )
    )
    if membership.role == MembershipRole.RESIDENT:
        query = query.where(RoomBooking.booked_by_user_id == current_user.id)
    else:
        query = query.where(_scoped_rooms_condition(database, membership, organization_id))
    booking = database.scalar(query)
    if booking is None:
        raise BookingNotFound
    return booking, _organization_timezone(organization).key


def change_booking_status(
    database: Session,
    current_user: User,
    organization_id: int,
    booking_id: int,
    action: str,
    request: BookingDecision | BookingCancelRequest | None,
    *,
    resident_cancel: bool = False,
) -> RoomBooking:
    existing = database.scalar(
        select(RoomBooking.room_id).where(
            RoomBooking.organization_id == organization_id,
            RoomBooking.id == booking_id,
        )
    )
    if existing is None:
        raise BookingNotFound
    _begin_serialized_write(database, existing)
    try:
        if resident_cancel:
            membership = _active_membership(
                database, organization_id, current_user, (MembershipRole.RESIDENT,)
            )
        else:
            membership = _active_membership(
                database, organization_id, current_user, tuple(MANAGEMENT_ROLES)
            )
        booking = database.scalar(
            select(RoomBooking)
            .options(
                selectinload(RoomBooking.room),
                selectinload(RoomBooking.booked_by),
                selectinload(RoomBooking.history).selectinload(
                    RoomBookingStatusHistory.actor
                ),
            )
            .where(
                RoomBooking.organization_id == organization_id,
                RoomBooking.id == booking_id,
            )
        )
        if booking is None:
            raise BookingNotFound
        if membership.role == MembershipRole.RESIDENT and booking.booked_by_user_id != current_user.id:
            raise BookingNotFound
        if membership.role != MembershipRole.RESIDENT and not scope_for(database, membership).covers_room(booking.room):
            raise BookingNotFound
        reason = getattr(request, "reason", None) if request is not None else None
        if action == "confirm":
            if booking.status != BookingStatus.PENDING:
                raise BookingConflict("Only pending bookings can be confirmed.")
            _require_room(database, organization_id, booking.room_id)
            if database.scalar(
                _blocking_booking_query(
                    organization_id,
                    booking.room_id,
                    booking.start_at,
                    booking.end_at,
                    exclude_booking_id=booking.id,
                )
            ) is not None:
                raise BookingConflict(
                    "Another booking now overlaps this request; it cannot be confirmed."
                )
            target_status = BookingStatus.CONFIRMED
        elif action == "reject":
            if booking.status != BookingStatus.PENDING:
                raise BookingConflict("Only pending bookings can be rejected.")
            target_status = BookingStatus.REJECTED
        elif action == "cancel":
            if booking.status not in (BookingStatus.PENDING, BookingStatus.CONFIRMED):
                raise BookingConflict("Only pending or confirmed bookings can be cancelled.")
            target_status = BookingStatus.CANCELLED
        elif action == "complete":
            if booking.status != BookingStatus.CONFIRMED:
                raise BookingConflict("Only confirmed bookings can be completed.")
            if booking.end_at > datetime.now(UTC):
                raise BookingConflict("A booking cannot be completed before it ends.")
            target_status = BookingStatus.COMPLETED
        else:
            raise BookingInvalid("Unsupported booking action")
        _set_status(database, booking, current_user, target_status, reason)
        database.flush()
        transition_id = database.scalar(
            select(RoomBookingStatusHistory.id)
            .where(RoomBookingStatusHistory.booking_id == booking.id)
            .order_by(RoomBookingStatusHistory.id.desc())
            .limit(1)
        )
        if transition_id is not None:
            notify_booking_status(
                database,
                booking,
                transition_id,
                current_user,
                resident_cancel=resident_cancel,
            )
        _persist(database)
        return booking
    except Exception:
        database.rollback()
        raise
