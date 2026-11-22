import re
from datetime import datetime
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from app.db.enums import BookingStatus, RoomType
from app.schemas.organization import StrictRequest


Amenity = Annotated[str, Field(min_length=1, max_length=60)]


class SpaceCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=120)
    room_type: RoomType
    description: str | None = Field(default=None, max_length=4000)
    capacity: int | None = Field(default=None, gt=0, le=10000)
    amenities: list[Amenity] = Field(default_factory=list, max_length=40)
    is_bookable: bool = False
    is_active: bool = True
    # Optional place in the building hierarchy. A floor implies its building/wing.
    building_id: int | None = Field(default=None, gt=0)
    floor_id: int | None = Field(default=None, gt=0)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Space name must not be blank")
        return value

    @field_validator("description", mode="before")
    @classmethod
    def trim_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("amenities")
    @classmethod
    def normalize_amenities(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Amenities must not be blank")
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise ValueError("Amenities must be unique")
        return normalized


class SpacePatch(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    room_type: RoomType | None = None
    description: str | None = Field(default=None, max_length=4000)
    capacity: int | None = Field(default=None, gt=0, le=10000)
    amenities: list[Amenity] | None = Field(default=None, max_length=40)
    is_bookable: bool | None = None
    is_active: bool | None = None
    # null clears the location
    building_id: int | None = Field(default=None, gt=0)
    floor_id: int | None = Field(default=None, gt=0)

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        return value

    @field_validator("name", "room_type", "is_bookable", "is_active")
    @classmethod
    def reject_null_nonnullable_fields(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value

    @field_validator("amenities")
    @classmethod
    def normalize_amenities(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            raise ValueError("Amenities must be a list")
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Amenities must not be blank")
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise ValueError("Amenities must be unique")
        return normalized


class SpaceView(StrictRequest):
    id: int
    organization_id: int
    name: str
    room_type: RoomType
    description: str | None
    capacity: int | None
    amenities: list[str]
    is_bookable: bool
    is_active: bool
    building_id: int | None = None
    block_id: int | None = None
    floor_id: int | None = None
    organization_timezone: str
    created_at: datetime
    updated_at: datetime


class SpaceList(StrictRequest):
    items: list[SpaceView]
    total: int
    limit: int
    offset: int


class BookingCreate(StrictRequest):
    start_local: datetime
    end_local: datetime
    purpose: str | None = Field(default=None, max_length=1000)
    attendee_count: int | None = Field(default=None, gt=0, le=10000)

    @field_validator("start_local", "end_local")
    @classmethod
    def require_unambiguous_local_input(cls, value: datetime) -> datetime:
        if value.tzinfo is not None and value.utcoffset() is not None:
            raise ValueError("Use local date and time without an offset")
        if value.second or value.microsecond:
            raise ValueError("Bookings use whole-minute start and end times")
        return value

    @field_validator("purpose", mode="before")
    @classmethod
    def trim_purpose(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_range(self):
        if self.end_local <= self.start_local:
            raise ValueError("End time must be later than start time")
        return self


class BookingDecision(StrictRequest):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a reason")
        return value


class BookingCancelRequest(StrictRequest):
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class BookingList(StrictRequest):
    items: list["BookingView"]
    total: int
    limit: int
    offset: int


class BookingStatusHistoryView(StrictRequest):
    id: int
    previous_status: BookingStatus | None
    new_status: BookingStatus
    actor_name: str
    note: str | None
    created_at: datetime


class BookingView(StrictRequest):
    id: int
    organization_id: int
    room_id: int
    room_name: str
    room_type: RoomType
    room_is_active: bool
    room_is_bookable: bool
    booked_by_user_id: int
    booked_by_name: str
    start_at: datetime
    end_at: datetime
    purpose: str | None
    attendee_count: int | None
    status: BookingStatus
    reviewed_by_user_id: int | None
    reviewed_at: datetime | None
    decision_reason: str | None
    organization_timezone: str
    created_at: datetime
    updated_at: datetime
    status_history: list[BookingStatusHistoryView]


class AvailabilityView(StrictRequest):
    available: bool
    organization_timezone: str


class RoomTypeList(StrictRequest):
    items: list[RoomType]


CONTACT_CATEGORIES = (
    "MANAGEMENT",
    "RECEPTION",
    "MAINTENANCE",
    "SECURITY",
    "FACILITIES",
    "HOSPITALITY",
    "OTHER",
)
SECTION_TYPES = ("FACILITY", "POLICY", "RESIDENT_INFO", "FAQ")
MANAGER_WIDGETS = ("maintenance", "bookings", "spaces", "information")
RESIDENT_SECTIONS = (
    "overview",
    "contacts",
    "facilities",
    "policies",
    "resident_info",
    "faqs",
)


def normalize_email(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if not normalized:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise ValueError("Enter a valid email address")
    return normalized
