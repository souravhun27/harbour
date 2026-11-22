from enum import Enum


class ValueEnum(str, Enum):
    def __str__(self) -> str:
        return self.value


class OrganizationType(ValueEnum):
    HOSTEL = "HOSTEL"
    RESIDENTIAL = "RESIDENTIAL"
    HOTEL = "HOTEL"
    COWORKING = "COWORKING"
    HEALTHCARE = "HEALTHCARE"
    OTHER = "OTHER"


class MembershipRole(ValueEnum):
    # v2: exactly one OWNER per organization (billing, delete/export, transfer).
    # ORGANIZATION_ADMIN is stored unchanged for compatibility and shown as "Co-admin".
    OWNER = "OWNER"
    ORGANIZATION_ADMIN = "ORGANIZATION_ADMIN"
    MANAGER = "MANAGER"
    STAFF = "STAFF"
    RESIDENT = "RESIDENT"


class MembershipStatus(ValueEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class RoomType(ValueEnum):
    ACCOMMODATION = "ACCOMMODATION"
    STUDY = "STUDY"
    COMMON = "COMMON"
    LAUNDRY = "LAUNDRY"
    GYM = "GYM"
    MEETING = "MEETING"
    EVENT = "EVENT"
    OTHER = "OTHER"


class AssetStatus(ValueEnum):
    ACTIVE = "ACTIVE"
    UNDER_MAINTENANCE = "UNDER_MAINTENANCE"
    RETIRED = "RETIRED"


class RequestStatus(ValueEnum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    ON_HOLD = "ON_HOLD"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class RequestSource(ValueEnum):
    MEMBER = "MEMBER"
    PUBLIC_QR = "PUBLIC_QR"


class Priority(ValueEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"


class AssignmentStatus(ValueEnum):
    ACTIVE = "ACTIVE"
    ACCEPTED = "ACCEPTED"
    COMPLETED = "COMPLETED"
    ENDED = "ENDED"


class BookingStatus(ValueEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class AnnouncementStatus(ValueEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class AnnouncementCategory(ValueEnum):
    GENERAL = "GENERAL"
    MAINTENANCE = "MAINTENANCE"
    SAFETY = "SAFETY"
    EVENT = "EVENT"
    FACILITY = "FACILITY"
    POLICY = "POLICY"


class AnnouncementAudience(ValueEnum):
    ALL = "ALL"
    RESIDENTS = "RESIDENTS"
    STAFF = "STAFF"
    MANAGERS = "MANAGERS"


class QRTargetType(ValueEnum):
    ROOM = "ROOM"
    ASSET = "ASSET"
    MAINTENANCE_REQUEST = "MAINTENANCE_REQUEST"


class InvitationStatus(ValueEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"



# Role tiers (v2). Powers nest: OWNER ⊇ co-admin (ORGANIZATION_ADMIN) ⊇ MANAGER.
# The action → role table that uses these lives in app/core/authz.py.
OWNER_ROLES: frozenset[MembershipRole] = frozenset({MembershipRole.OWNER})
ADMIN_ROLES: frozenset[MembershipRole] = frozenset(
    {MembershipRole.OWNER, MembershipRole.ORGANIZATION_ADMIN}
)
MANAGEMENT_ROLES: frozenset[MembershipRole] = frozenset(
    {MembershipRole.OWNER, MembershipRole.ORGANIZATION_ADMIN, MembershipRole.MANAGER}
)


class ScopeKind(ValueEnum):
    """v2 stage 3: one piece of a manager's or staff member's working area."""

    COMMON_AREAS = "COMMON_AREAS"
    BUILDING = "BUILDING"
    FLOOR = "FLOOR"


class JoinRequestStatus(ValueEnum):
    """v2 joining: a resident who used a join code waits for a manager."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class SubscriptionStatus(ValueEnum):
    TRIAL = "TRIAL"
    ACTIVE = "ACTIVE"
    PAST_DUE = "PAST_DUE"
    SUSPENDED = "SUSPENDED"
    CANCELLED = "CANCELLED"


def has_management_authority(role: "MembershipRole | str | None") -> bool:
    if role is None:
        return False
    try:
        return MembershipRole(role) in MANAGEMENT_ROLES
    except ValueError:
        return False
