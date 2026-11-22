from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.enums import InvitationStatus, MembershipRole, MembershipStatus
from app.schemas.auth import StrictRequest, _EMAIL_PATTERN


INVITABLE_ROLES = (
    MembershipRole.RESIDENT,
    MembershipRole.STAFF,
    MembershipRole.ORGANIZATION_ADMIN,
    MembershipRole.MANAGER,
)


def _normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) > 320 or not _EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Enter a valid email address")
    return normalized


class InvitationArea(StrictRequest):
    whole_organization: bool = False
    common_areas: bool = False
    building_ids: list[int] = Field(default_factory=list, max_length=200)
    floor_ids: list[int] = Field(default_factory=list, max_length=500)


class InvitationCreateRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    role: MembershipRole
    # v2: optional position from the workspace template; must sit on ``role``.
    position_key: str | None = Field(default=None, min_length=1, max_length=40)
    # v2 joining: chosen up front, applied when the person accepts.
    full_name: str | None = Field(default=None, max_length=160)
    area: InvitationArea | None = None  # managers and staff
    team_id: int | None = Field(default=None, ge=1)  # staff
    room_id: int | None = Field(default=None, ge=1)  # residents: their flat

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("role")
    @classmethod
    def only_invitable_roles(cls, value: MembershipRole) -> MembershipRole:
        if value not in INVITABLE_ROLES:
            raise ValueError("Invitations can only be sent for resident or staff roles")
        return value


class InvitationTokenRequest(StrictRequest):
    token: str = Field(min_length=20, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class InvitationAcceptNewUserRequest(InvitationTokenRequest):
    full_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("full_name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank")
        return normalized


class InvitationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: MembershipRole
    status: InvitationStatus
    invited_by_name: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    position_key: str | None = None
    position_label: str | None = None
    full_name: str | None = None
    area_label: str | None = None
    team_name: str | None = None
    room_label: str | None = None


class InvitationCreated(BaseModel):
    invitation: InvitationSummary
    invite_path: str
    invite_url: str
    email_delivery: str = "NOT_CONFIGURED"
    notice: str = (
        "Harbour does not send email. Share this link with the invitee yourself; "
        "it is shown only once."
    )


class InvitationPage(BaseModel):
    items: list[InvitationSummary]
    total: int
    page: int
    page_size: int


class InvitationPreview(BaseModel):
    status: InvitationStatus
    organization_name: str | None = None
    role: MembershipRole | None = None
    email: str | None = None
    expires_at: datetime | None = None
    account_exists: bool | None = None


class InvitationAcceptance(BaseModel):
    organization_id: int
    organization_name: str
    role: MembershipRole
    status: MembershipStatus
    email: str


class MemberDirectoryPage(BaseModel):
    items: list["MemberDirectoryItem"]
    total: int
    page: int
    page_size: int


class MemberDirectoryItem(BaseModel):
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
    area_label: str | None = None  # v2 stage 3: managers and staff only
    home_room_id: int | None = None  # v2 joining: residents' flat
    home_label: str | None = None


MemberDirectoryPage.model_rebuild()
