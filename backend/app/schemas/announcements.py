from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.organization import StrictRequest


AnnouncementCategory = Literal[
    "GENERAL", "MAINTENANCE", "SAFETY", "EVENT", "FACILITY", "POLICY"
]
AnnouncementAudience = Literal["ALL", "RESIDENTS", "STAFF", "MANAGERS"]
AnnouncementStatus = Literal["DRAFT", "PUBLISHED", "ARCHIVED"]


def _clean_text(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Content must not be blank")
    return normalized


def _aware_datetime(value: datetime | None) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError("Expiry time must include a timezone offset")
    return value


class AnnouncementCreate(StrictRequest):
    title: str = Field(min_length=1, max_length=180)
    body: str = Field(min_length=1, max_length=12000)
    category: AnnouncementCategory = "GENERAL"
    audience: AnnouncementAudience = "ALL"
    expires_at: datetime | None = None
    is_pinned: bool = False

    @field_validator("title", "body")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        return _clean_text(value)

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime | None) -> datetime | None:
        return _aware_datetime(value)


class AnnouncementPatch(StrictRequest):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    body: str | None = Field(default=None, min_length=1, max_length=12000)
    category: AnnouncementCategory | None = None
    audience: AnnouncementAudience | None = None
    expires_at: datetime | None = None
    is_pinned: bool | None = None

    @field_validator("title", "body")
    @classmethod
    def normalize_content(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text(value)

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime | None) -> datetime | None:
        return _aware_datetime(value)


class AnnouncementView(StrictRequest):
    id: int
    organization_id: int
    title: str
    body: str
    category: AnnouncementCategory
    audience: AnnouncementAudience
    status: AnnouncementStatus
    is_pinned: bool
    created_by_name: str
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None
    expires_at: datetime | None


class AnnouncementList(StrictRequest):
    items: list[AnnouncementView]
    total: int
    limit: int
    offset: int


class NotificationView(StrictRequest):
    id: int
    notification_type: str
    title: str
    message: str
    read_at: datetime | None
    created_at: datetime
    resource_type: str | None
    resource_id: int | None
    destination: str | None


class NotificationList(StrictRequest):
    items: list[NotificationView]
    total: int
    limit: int
    offset: int


class UnreadCountView(StrictRequest):
    unread_count: int


class ReadAllView(StrictRequest):
    updated_count: int
