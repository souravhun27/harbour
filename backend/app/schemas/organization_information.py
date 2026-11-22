from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.db.enums import OrganizationType
from app.schemas.bookings import (
    CONTACT_CATEGORIES,
    MANAGER_WIDGETS,
    RESIDENT_SECTIONS,
    SECTION_TYPES,
    normalize_email,
)
from app.schemas.organization import StrictRequest


ContactCategory = Literal[
    "MANAGEMENT",
    "RECEPTION",
    "MAINTENANCE",
    "SECURITY",
    "FACILITIES",
    "HOSPITALITY",
    "EMERGENCY",
    "MEDICAL",
    "HOUSEKEEPING",
    "OTHER",
]
Audience = Literal["ALL", "RESIDENTS", "STAFF", "MANAGERS"]
InformationSectionType = Literal["FACILITY", "POLICY", "RESIDENT_INFO", "FAQ"]
ManagerWidget = Literal["maintenance", "bookings", "spaces", "information"]
ResidentSection = Literal[
    "overview", "contacts", "facilities", "policies", "resident_info", "faqs"
]


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def _validate_phone(value: str | None) -> str | None:
    normalized = _clean_text(value)
    if normalized is None:
        return None
    digits = [character for character in normalized if character.isdigit()]
    if not 7 <= len(digits) <= 15 or any(
        character not in "+0123456789().- " for character in normalized
    ):
        raise ValueError("Enter a phone number with 7 to 15 digits")
    return normalized


def _validate_url(value: str | None) -> str | None:
    normalized = _clean_text(value)
    if normalized is None:
        return None
    try:
        parsed = urlsplit(normalized)
        hostname = parsed.hostname
        valid_port = parsed.port is None or 1 <= parsed.port <= 65535
    except ValueError as exc:
        raise ValueError("Enter a valid website URL") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or not valid_port
    ):
        raise ValueError("Website URL must use http or https")
    return normalized


class OrganizationProfilePatch(StrictRequest):
    building_name: str | None = Field(default=None, max_length=160)
    introduction: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=12000)
    address: str | None = Field(default=None, max_length=500)
    contact_email: str | None = Field(default=None, max_length=320)
    contact_phone: str | None = Field(default=None, max_length=40)
    website_url: str | None = Field(default=None, max_length=500)
    office_hours: str | None = Field(default=None, max_length=1000)
    office_location: str | None = Field(default=None, max_length=500)
    maintenance_contact: str | None = Field(default=None, max_length=500)
    management_contact: str | None = Field(default=None, max_length=500)
    support_contact: str | None = Field(default=None, max_length=500)
    general_notices: str | None = Field(default=None, max_length=12000)
    accessibility_information: str | None = Field(default=None, max_length=12000)
    wifi_instructions: str | None = Field(default=None, max_length=12000)
    parking_information: str | None = Field(default=None, max_length=12000)
    visitor_policy: str | None = Field(default=None, max_length=12000)
    quiet_hours: str | None = Field(default=None, max_length=500)
    shared_space_rules: str | None = Field(default=None, max_length=12000)
    waste_instructions: str | None = Field(default=None, max_length=12000)
    move_in_information: str | None = Field(default=None, max_length=12000)
    maintenance_instructions: str | None = Field(default=None, max_length=12000)
    emergency_procedures: str | None = Field(default=None, max_length=12000)
    is_published: bool | None = None

    @field_validator(
        "building_name",
        "introduction",
        "description",
        "address",
        "office_hours",
        "office_location",
        "maintenance_contact",
        "management_contact",
        "support_contact",
        "general_notices",
        "accessibility_information",
        "wifi_instructions",
        "parking_information",
        "visitor_policy",
        "quiet_hours",
        "shared_space_rules",
        "waste_instructions",
        "move_in_information",
        "maintenance_instructions",
        "emergency_procedures",
        mode="before",
    )
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _clean_text(value)

    @field_validator("contact_email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("contact_phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return _validate_phone(value)

    @field_validator("website_url")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        return _validate_url(value)

    @field_validator("is_published")
    @classmethod
    def publication_flag_must_be_boolean(cls, value: bool | None) -> bool:
        if value is None:
            raise ValueError("Publication status cannot be null")
        return value


class OrganizationProfileView(StrictRequest):
    building_name: str | None
    introduction: str | None
    description: str | None
    address: str | None
    contact_email: str | None
    contact_phone: str | None
    website_url: str | None
    office_hours: str | None
    office_location: str | None
    maintenance_contact: str | None
    management_contact: str | None
    support_contact: str | None
    general_notices: str | None
    accessibility_information: str | None
    wifi_instructions: str | None
    parking_information: str | None
    visitor_policy: str | None
    quiet_hours: str | None
    shared_space_rules: str | None
    waste_instructions: str | None
    move_in_information: str | None
    maintenance_instructions: str | None
    emergency_procedures: str | None
    is_published: bool
    updated_at: datetime | None


class OrganizationContactCreate(StrictRequest):
    display_name: str = Field(min_length=1, max_length=160)
    category: ContactCategory
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=320)
    availability: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=500)
    audience: Audience = "ALL"
    is_emergency: bool = False
    display_order: int = Field(default=0, ge=0, le=10000)
    is_published: bool = False

    @field_validator("display_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Contact name must not be blank")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return _validate_phone(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("availability", "description", mode="before")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _clean_text(value)


class OrganizationContactPatch(StrictRequest):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    category: ContactCategory | None = None
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=320)
    availability: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=500)
    audience: Audience | None = None
    is_emergency: bool | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)
    is_published: bool | None = None
    is_archived: bool | None = None

    @field_validator("display_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Contact name must not be blank")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return _validate_phone(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return normalize_email(value)

    @field_validator("availability", "description", "location", mode="before")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _clean_text(value)

    @field_validator(
        "display_name",
        "category",
        "audience",
        "is_emergency",
        "display_order",
        "is_published",
        "is_archived",
    )
    @classmethod
    def required_fields_must_not_be_null(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value


class OrganizationContactView(StrictRequest):
    id: int
    display_name: str
    category: ContactCategory
    phone: str | None
    email: str | None
    availability: str | None
    description: str | None
    location: str | None = None
    audience: Audience = "ALL"
    is_emergency: bool
    display_order: int
    is_published: bool
    is_archived: bool = False
    updated_at: datetime


class OrganizationInformationSectionCreate(StrictRequest):
    section_type: InformationSectionType
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=12000)
    audience: Audience = "ALL"
    display_order: int = Field(default=0, ge=0, le=10000)
    is_published: bool = False

    @field_validator("title", "content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title and content must not be blank")
        return value


class OrganizationInformationSectionPatch(StrictRequest):
    section_type: InformationSectionType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str | None = Field(default=None, min_length=1, max_length=12000)
    audience: Audience | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)
    is_published: bool | None = None
    is_archived: bool | None = None

    @field_validator("title", "content")
    @classmethod
    def normalize_content(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Title and content must not be blank")
        return value

    @field_validator(
        "section_type", "title", "content", "audience", "display_order", "is_published", "is_archived"
    )
    @classmethod
    def required_fields_must_not_be_null(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value


class OrganizationInformationSectionView(StrictRequest):
    id: int
    section_type: InformationSectionType
    title: str
    content: str
    audience: Audience = "ALL"
    display_order: int
    is_published: bool
    is_archived: bool = False
    updated_at: datetime


class DashboardPreferencePatch(StrictRequest):
    manager_widgets: list[ManagerWidget] = Field(
        min_length=1, max_length=len(MANAGER_WIDGETS)
    )
    resident_sections: list[ResidentSection] = Field(
        min_length=1, max_length=len(RESIDENT_SECTIONS)
    )

    @field_validator("manager_widgets")
    @classmethod
    def validate_manager_widgets(cls, values: list[ManagerWidget]) -> list[ManagerWidget]:
        if len(set(values)) != len(values):
            raise ValueError("Manager dashboard widgets must be unique")
        return values

    @field_validator("resident_sections")
    @classmethod
    def validate_resident_sections(cls, values: list[ResidentSection]) -> list[ResidentSection]:
        if len(set(values)) != len(values):
            raise ValueError("Resident information sections must be unique")
        return values


class DashboardPreferenceView(DashboardPreferencePatch):
    pass


class OrganizationInformationPublic(StrictRequest):
    organization_id: int
    organization_name: str
    organization_type: OrganizationType
    organization_timezone: str
    profile: OrganizationProfileView
    contacts: list[OrganizationContactView]
    sections: list[OrganizationInformationSectionView]
    resident_sections: list[ResidentSection]


class OrganizationInformationManage(OrganizationInformationPublic):
    contacts: list[OrganizationContactView]
    sections: list[OrganizationInformationSectionView]
    manager_widgets: list[ManagerWidget]
