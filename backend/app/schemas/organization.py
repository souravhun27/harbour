import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.enums import MembershipRole, MembershipStatus, OrganizationType


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrganizationCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    organization_type: OrganizationType
    slug: str | None = Field(default=None, min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Organization name must not be blank")
        return value

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
            raise ValueError("Slug must contain lowercase letters, numbers, and hyphens")
        return value


class OrganizationPatchRequest(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    organization_type: OrganizationType | None = None
    slug: str | None = Field(default=None, min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Organization name must not be blank")
        return value

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
            raise ValueError("Slug must contain lowercase letters, numbers, and hyphens")
        return value

    @field_validator("name", "organization_type", "slug")
    @classmethod
    def reject_null_organization_fields(cls, value):
        if value is None:
            raise ValueError("Organization fields cannot be null")
        return value


class OrganizationSettings(StrictRequest):
    timezone: str = "UTC"
    default_language: str = "en"
    contact_email: str | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        value = value.strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA time zone") from exc
        return value

    @field_validator("default_language")
    @classmethod
    def validate_language(cls, value: str) -> str:
        value = value.strip()
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", value):
            raise ValueError("Use a supported language tag such as en or en-US")
        return value

    @field_validator("contact_email")
    @classmethod
    def normalize_contact_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid contact email address")
        return value


class OrganizationSettingsPatch(StrictRequest):
    timezone: str | None = None
    default_language: str | None = None
    contact_email: str | None = None


class MembershipSummary(BaseModel):
    id: int
    user_id: int
    full_name: str
    email: str
    user_is_active: bool
    role: MembershipRole
    status: MembershipStatus
    created_at: datetime
    updated_at: datetime
    position_key: str | None = None
    position_label: str | None = None


class OrganizationMembershipView(BaseModel):
    organization_id: int
    organization_name: str
    organization_slug: str
    organization_type: OrganizationType
    organization_is_active: bool
    membership_id: int
    role: MembershipRole
    status: MembershipStatus
    position_key: str | None = None
    position_label: str | None = None
    member_label: str | None = None
    # v2 joining: a resident's own flat, used to pre-fill their request form.
    home_room_id: int | None = None
    home_label: str | None = None


class OrganizationResponse(BaseModel):
    id: int
    name: str
    slug: str
    organization_type: OrganizationType
    is_active: bool
    settings: OrganizationSettings
    member_count: int
    active_manager_count: int
    created_at: datetime
    updated_at: datetime


class OrganizationListResponse(BaseModel):
    items: list[OrganizationResponse]
    total: int
    limit: int
    offset: int


class OrganizationStatusPatch(StrictRequest):
    is_active: bool


class MembershipRolePatch(StrictRequest):
    role: MembershipRole
