import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.enums import MembershipRole, MembershipStatus, OrganizationType


_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictRequest):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    organization_name: str = Field(min_length=1, max_length=160)
    organization_type: OrganizationType
    # Creating a workspace always makes the registrant its Owner. Managers,
    # staff, residents and co-admins join through invitations. The field is
    # accepted only for backward compatibility (OWNER or the legacy
    # ORGANIZATION_ADMIN value; either way the registrant becomes the Owner).
    membership_role: MembershipRole | None = None

    @field_validator("membership_role")
    @classmethod
    def only_owner_role(cls, value: MembershipRole | None) -> MembershipRole | None:
        if value is not None and value not in (MembershipRole.OWNER, MembershipRole.ORGANIZATION_ADMIN):
            raise ValueError(
                "New workspaces are created by their Organization Admin. "
                "Managers, staff and residents join by invitation."
            )
        return value

    @field_validator("email")
    @classmethod
    def normalize_and_validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if len(normalized) > 320 or not _EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Enter a valid email address")
        return normalized

    @field_validator("full_name", "organization_name")
    @classmethod
    def trim_required_names(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank")
        return normalized


class LoginRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_and_validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if len(normalized) > 320 or not _EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class RegisteredOrganization(BaseModel):
    id: int
    name: str
    role: MembershipRole
    status: MembershipStatus


class RegisterResponse(BaseModel):
    id: int
    full_name: str
    email: str
    organization: RegisteredOrganization


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class OrganizationMembershipProfile(BaseModel):
    organization_id: int
    organization_name: str
    role: MembershipRole
    status: MembershipStatus
    organization_slug: str | None = None


class UserProfile(BaseModel):
    id: int
    full_name: str
    email: str
    is_active: bool
    is_platform_admin: bool
    memberships: list[OrganizationMembershipProfile]
    # True only for a session opened at /hq with the authenticator code.
    hq_session: bool = False


class HQPasswordStep(LoginRequest):
    pass


class HQCodeStep(StrictRequest):
    challenge: str = Field(min_length=20, max_length=2000)
    code: str = Field(min_length=6, max_length=12)


class ForgotPasswordRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def normalize_and_validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if len(normalized) > 320 or not _EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class ResetPasswordRequest(StrictRequest):
    token: str = Field(min_length=20, max_length=128)
    password: str = Field(min_length=12, max_length=128)


class GenericMessageResponse(BaseModel):
    message: str


class ChangePasswordRequest(StrictRequest):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)
