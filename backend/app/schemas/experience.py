from typing import Literal

from pydantic import Field, field_validator

from app.schemas.organization import StrictRequest
from app.schemas.organization_information import Audience

RoleName = Literal["RESIDENT", "STAFF", "MANAGER"]
FieldType = Literal[
    "SHORT_TEXT", "LONG_TEXT", "PHONE", "EMAIL", "URL", "BOOLEAN", "DATE"
]


class LayoutItem(StrictRequest):
    widget: str = Field(min_length=1, max_length=40)
    visible: bool
    title: str | None = Field(default=None, max_length=40)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if "<" in value or ">" in value:
            raise ValueError("Headings are plain text")
        return value or None


class LayoutRequest(StrictRequest):
    sections: list[LayoutItem] = Field(min_length=1, max_length=20)


class PersonalItem(StrictRequest):
    widget: str = Field(min_length=1, max_length=40)
    visible: bool


class PersonalLayoutRequest(StrictRequest):
    sections: list[PersonalItem] = Field(min_length=1, max_length=20)


class ExperienceSettingsPatch(StrictRequest):
    labels: dict[str, str | None] | None = None
    disabled_features: list[str] | None = Field(default=None, max_length=20)


class PresetChangeRequest(StrictRequest):
    preset: str = Field(min_length=1, max_length=24)
    strategy: Literal["preview", "keep", "merge", "reset"] = "preview"
    confirm: bool = False


class FieldCreate(StrictRequest):
    key: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
    label: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    field_type: FieldType
    is_required: bool = False
    audience: Audience = "ALL"
    display_order: int = Field(default=0, ge=0, le=10000)

    @field_validator("label", "description")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("label")
    @classmethod
    def label_required(cls, value: str | None) -> str:
        if not value:
            raise ValueError("Label must not be blank")
        return value


class FieldPatch(StrictRequest):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    is_required: bool | None = None
    audience: Audience | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)
    is_archived: bool | None = None

    @field_validator("label")
    @classmethod
    def strip_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Label must not be blank")
        return value

    @field_validator("label", "is_required", "audience", "display_order", "is_archived")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value


class FieldValueRequest(StrictRequest):
    value: str | None = Field(default=None, max_length=4000)


class ConversationCreate(StrictRequest):
    subject: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=2000)


class MessageCreate(StrictRequest):
    body: str = Field(min_length=1, max_length=2000)
