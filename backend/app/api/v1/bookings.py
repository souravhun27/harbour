from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.enums import BookingStatus, RoomType
from app.db.models import RoomBooking, User
from app.db.session import get_db
from app.schemas.bookings import (
    AvailabilityView,
    BookingCancelRequest,
    BookingCreate,
    BookingDecision,
    BookingList,
    BookingStatusHistoryView,
    BookingView,
    SpaceCreate,
    SpaceList,
    SpacePatch,
    SpaceView,
)
from app.services import bookings as booking_service


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, booking_service.BookingNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Space, booking, or organization not found",
        ) from None
    if isinstance(error, booking_service.BookingForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, booking_service.BookingConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error) or "The booking conflicts with the current state",
        ) from None
    if isinstance(error, booking_service.BookingInvalid):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error) or "Invalid booking request",
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (
        booking_service.BookingNotFound,
        booking_service.BookingForbidden,
        booking_service.BookingConflict,
        booking_service.BookingInvalid,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


def _space_response(room, timezone: str) -> SpaceView:
    return SpaceView(
        id=room.id,
        organization_id=room.organization_id,
        name=room.name,
        room_type=room.room_type,
        description=room.description,
        capacity=room.capacity,
        amenities=room.amenities or [],
        is_bookable=room.is_bookable,
        is_active=room.is_active,
        building_id=room.building_id,
        block_id=room.block_id,
        floor_id=room.floor_id,
        organization_timezone=timezone,
        created_at=room.created_at,
        updated_at=room.updated_at,
    )


def _booking_response(
    booking: RoomBooking, timezone: str
) -> BookingView:
    room = booking.room
    booked_by = booking.booked_by
    histories = sorted(
        booking.history,
        key=lambda history: (history.created_at, history.id),
    )
    return BookingView(
        id=booking.id,
        organization_id=booking.organization_id,
        room_id=booking.room_id,
        room_name=room.name,
        room_type=room.room_type,
        room_is_active=room.is_active,
        room_is_bookable=room.is_bookable,
        booked_by_user_id=booking.booked_by_user_id,
        booked_by_name=booked_by.full_name,
        start_at=booking.start_at,
        end_at=booking.end_at,
        purpose=booking.purpose,
        attendee_count=booking.attendee_count,
        status=booking.status,
        reviewed_by_user_id=booking.reviewed_by_user_id,
        reviewed_at=booking.reviewed_at,
        decision_reason=booking.decision_reason,
        organization_timezone=timezone,
        created_at=booking.created_at,
        updated_at=booking.updated_at,
        status_history=[
            BookingStatusHistoryView(
                id=history.id,
                previous_status=history.previous_status,
                new_status=history.new_status,
                actor_name=history.actor.full_name,
                note=history.note,
                created_at=history.created_at,
            )
            for history in histories
        ],
    )


@router.get("/{organization_id}/spaces", response_model=SpaceList)
def get_spaces(
    organization_id: int,
    search: str | None = Query(default=None, min_length=1, max_length=120),
    room_type: RoomType | None = None,
    include_inactive: bool = False,
    bookable_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> SpaceList:
    # Only organization managers may opt into viewing inactive spaces.
    rooms, total, timezone = _call(
        booking_service.list_spaces,
        database,
        current_user,
        organization_id,
        limit=limit,
        offset=offset,
        search=search,
        room_type=room_type,
        manager=include_inactive,
        bookable_only=bookable_only,
    )
    return SpaceList(
        items=[_space_response(room, timezone) for room in rooms],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{organization_id}/spaces",
    response_model=SpaceView,
    status_code=status.HTTP_201_CREATED,
)
def create_space(
    organization_id: int,
    payload: SpaceCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> SpaceView:
    room = _call(
        booking_service.create_space,
        database,
        current_user,
        organization_id,
        payload,
    )
    organization = room.organization
    timezone = booking_service._organization_timezone(organization).key
    return _space_response(room, timezone)


@router.patch("/{organization_id}/spaces/{room_id}", response_model=SpaceView)
def patch_space(
    organization_id: int,
    room_id: int,
    payload: SpacePatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> SpaceView:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    room = _call(
        booking_service.update_space,
        database,
        current_user,
        organization_id,
        room_id,
        payload,
    )
    timezone = booking_service._organization_timezone(room.organization).key
    return _space_response(room, timezone)


@router.get(
    "/{organization_id}/spaces/{room_id}/availability",
    response_model=AvailabilityView,
)
def space_availability(
    organization_id: int,
    room_id: int,
    start_local: datetime,
    end_local: datetime,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AvailabilityView:
    available, timezone = _call(
        booking_service.check_availability,
        database,
        current_user,
        organization_id,
        room_id,
        start_local,
        end_local,
    )
    return AvailabilityView(
        available=available, organization_timezone=timezone
    )


@router.post(
    "/{organization_id}/spaces/{room_id}/bookings",
    response_model=BookingView,
    status_code=status.HTTP_201_CREATED,
)
def request_booking(
    organization_id: int,
    room_id: int,
    payload: BookingCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    booking = _call(
        booking_service.create_booking,
        database,
        current_user,
        organization_id,
        room_id,
        payload,
    )
    timezone = booking_service._organization_timezone(booking.organization).key
    return _booking_response(booking, timezone)


@router.get("/{organization_id}/bookings", response_model=BookingList)
def get_bookings(
    organization_id: int,
    booking_status: BookingStatus | None = Query(default=None, alias="status"),
    room_id: int | None = Query(default=None, gt=0),
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    manager: bool = False,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingList:
    for field, value in (("from_at", from_at), ("to_at", to_at)):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field} must include a timezone offset",
            )
    if from_at is not None and to_at is not None and from_at >= to_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="from_at must be earlier than to_at",
        )
    bookings, total, timezone = _call(
        booking_service.list_bookings,
        database,
        current_user,
        organization_id,
        limit=limit,
        offset=offset,
        manager=manager,
        status=booking_status,
        room_id=room_id,
        start_at=from_at,
        end_at=to_at,
    )
    return BookingList(
        items=[_booking_response(booking, timezone) for booking in bookings],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{organization_id}/bookings/{booking_id}", response_model=BookingView
)
def booking_detail(
    organization_id: int,
    booking_id: int,
    manager: bool = False,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    booking, timezone = _call(
        booking_service.get_booking,
        database,
        current_user,
        organization_id,
        booking_id,
        manager=manager,
    )
    return _booking_response(booking, timezone)


def _transition(
    organization_id: int,
    booking_id: int,
    action: str,
    payload: BookingDecision | BookingCancelRequest | None,
    current_user: User,
    database: Session,
    *,
    resident_cancel: bool = False,
) -> BookingView:
    booking = _call(
        booking_service.change_booking_status,
        database,
        current_user,
        organization_id,
        booking_id,
        action,
        payload,
        resident_cancel=resident_cancel,
    )
    timezone = booking_service._organization_timezone(booking.organization).key
    return _booking_response(booking, timezone)


@router.post(
    "/{organization_id}/bookings/{booking_id}/confirm",
    response_model=BookingView,
)
def confirm_booking(
    organization_id: int,
    booking_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    return _transition(
        organization_id, booking_id, "confirm", None, current_user, database
    )


@router.post(
    "/{organization_id}/bookings/{booking_id}/reject",
    response_model=BookingView,
)
def reject_booking(
    organization_id: int,
    booking_id: int,
    payload: BookingDecision,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    return _transition(
        organization_id, booking_id, "reject", payload, current_user, database
    )


@router.post(
    "/{organization_id}/bookings/{booking_id}/cancel",
    response_model=BookingView,
)
def cancel_booking(
    organization_id: int,
    booking_id: int,
    payload: BookingCancelRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    return _transition(
        organization_id,
        booking_id,
        "cancel",
        payload,
        current_user,
        database,
        resident_cancel=True,
    )


@router.post(
    "/{organization_id}/bookings/{booking_id}/manager-cancel",
    response_model=BookingView,
)
def manager_cancel_booking(
    organization_id: int,
    booking_id: int,
    payload: BookingDecision,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    return _transition(
        organization_id, booking_id, "cancel", payload, current_user, database
    )


@router.post(
    "/{organization_id}/bookings/{booking_id}/complete",
    response_model=BookingView,
)
def complete_booking(
    organization_id: int,
    booking_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> BookingView:
    return _transition(
        organization_id, booking_id, "complete", None, current_user, database
    )
