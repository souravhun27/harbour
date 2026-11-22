"""Fixed default positions and organization templates (Harbour v2, Stage 2).

A *position* answers "what can this person do?". In this stage positions are
fixed (defined here, not editable) and every position sits on a *base role*,
one of the v1 membership roles. The base role keeps every existing permission
check working (compatibility layer); the position adds a precise permission set
and a human label ("Caretaker", "Warden", ...).

Rules
* A template is picked from the organization type and may be switched by the
  owner or a co-admin. Every template contains the five core positions
  (owner, co-admin, manager, technician, member) plus its own extras.
* A position's permissions never exceed what its base role can already do, so
  positions can't widen access while scopes (Stage 3) are not built yet.
* Nobody can give a position that carries a permission they don't hold.
* Owner-only powers (billing, deletion, ownership transfer) are not
  permissions at all; they can never be granted through a position.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.db.enums import MembershipRole, OrganizationType


class Permission(str, Enum):
    REQUESTS_REPORT = "requests.report"
    REQUESTS_VIEW = "requests.view"
    REQUESTS_ASSIGN = "requests.assign"
    REQUESTS_WORK = "requests.work"
    REQUESTS_CLOSE = "requests.close"
    BOOKINGS_REQUEST = "bookings.request"
    BOOKINGS_APPROVE = "bookings.approve"
    NOTICES_PUBLISH = "notices.publish"
    PEOPLE_INVITE_MEMBERS = "people.invite_members"
    PEOPLE_INVITE_STAFF = "people.invite_staff"
    PEOPLE_MANAGE = "people.manage"
    ANALYTICS_VIEW = "analytics.view"
    ANALYTICS_EXPORT = "analytics.export"
    SETTINGS_EDIT = "settings.edit"


PERMISSION_LABELS: dict[Permission, str] = {
    Permission.REQUESTS_REPORT: "Report problems",
    Permission.REQUESTS_VIEW: "View requests",
    Permission.REQUESTS_ASSIGN: "Assign requests",
    Permission.REQUESTS_WORK: "Work on requests",
    Permission.REQUESTS_CLOSE: "Close requests",
    Permission.BOOKINGS_REQUEST: "Book spaces",
    Permission.BOOKINGS_APPROVE: "Approve bookings",
    Permission.NOTICES_PUBLISH: "Publish notices",
    Permission.PEOPLE_INVITE_MEMBERS: "Invite members",
    Permission.PEOPLE_INVITE_STAFF: "Invite staff",
    Permission.PEOPLE_MANAGE: "Manage people and positions",
    Permission.ANALYTICS_VIEW: "View analytics",
    Permission.ANALYTICS_EXPORT: "Export analytics",
    Permission.SETTINGS_EDIT: "Edit workspace settings",
}

P = Permission

# What each v1 role can already do. A position's permissions must be a subset
# of its base role's ceiling (checked at import time below).
ROLE_CEILING: dict[MembershipRole, frozenset[Permission]] = {
    MembershipRole.RESIDENT: frozenset({P.REQUESTS_REPORT, P.BOOKINGS_REQUEST}),
    MembershipRole.STAFF: frozenset(
        {P.REQUESTS_REPORT, P.REQUESTS_VIEW, P.REQUESTS_WORK, P.REQUESTS_CLOSE, P.BOOKINGS_REQUEST}
    ),
    MembershipRole.MANAGER: frozenset(
        {
            P.REQUESTS_REPORT, P.REQUESTS_VIEW, P.REQUESTS_ASSIGN, P.REQUESTS_WORK, P.REQUESTS_CLOSE,
            P.BOOKINGS_REQUEST, P.BOOKINGS_APPROVE, P.NOTICES_PUBLISH,
            P.PEOPLE_INVITE_MEMBERS, P.PEOPLE_INVITE_STAFF, P.ANALYTICS_VIEW, P.ANALYTICS_EXPORT,
        }
    ),
}
ROLE_CEILING[MembershipRole.ORGANIZATION_ADMIN] = frozenset(Permission)
ROLE_CEILING[MembershipRole.OWNER] = frozenset(Permission)


@dataclass(frozen=True)
class Position:
    key: str
    label: str
    base_role: MembershipRole
    permissions: frozenset[Permission]
    description: str
    assignable: bool = True  # owner / co-admin seats are handled elsewhere

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "base_role": self.base_role.value,
            "description": self.description,
            "assignable": self.assignable,
            "permissions": sorted(p.value for p in self.permissions),
        }


def _pos(key, label, role, perms, description, assignable=True) -> Position:
    return Position(key, label, role, frozenset(perms), description, assignable)


MANAGER_PERMS = ROLE_CEILING[MembershipRole.MANAGER]
TECH_PERMS = {P.REQUESTS_REPORT, P.REQUESTS_VIEW, P.REQUESTS_WORK, P.REQUESTS_CLOSE, P.BOOKINGS_REQUEST}
MEMBER_PERMS = {P.REQUESTS_REPORT, P.BOOKINGS_REQUEST}

CORE = {
    "owner": _pos("owner", "Owner", MembershipRole.OWNER, Permission, "Owns the workspace. Billing, transfer and deletion are owner-only.", False),
    "co_admin": _pos("co_admin", "Co-admin", MembershipRole.ORGANIZATION_ADMIN, Permission, "Runs settings and people with the owner.", False),
    "manager": _pos("manager", "Manager", MembershipRole.MANAGER, MANAGER_PERMS, "Runs day-to-day operations for the whole workspace."),
    "technician": _pos("technician", "Technician", MembershipRole.STAFF, TECH_PERMS, "Works on the jobs assigned to them."),
}


def _member(label: str) -> Position:
    return _pos("member", label, MembershipRole.RESIDENT, MEMBER_PERMS, f"{label}: reports problems and books spaces.")


CARETAKER = _pos("caretaker", "Caretaker", MembershipRole.STAFF, TECH_PERMS, "Looks after the building day to day and handles small jobs.")


@dataclass(frozen=True)
class Template:
    key: str
    label: str
    description: str
    member_label: str
    positions: tuple[Position, ...]
    default_teams: tuple[str, ...]

    def position(self, key: str) -> Position | None:
        return next((p for p in self.positions if p.key == key), None)

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
            "member_label": self.member_label,
            "positions": [p.as_dict() for p in self.positions],
            "default_teams": list(self.default_teams),
        }


def _template(key, label, description, member_label, extras, teams) -> Template:
    positions = (
        CORE["owner"], CORE["co_admin"], *[p for p in extras if p.base_role == MembershipRole.MANAGER],
        CORE["manager"], *[p for p in extras if p.base_role == MembershipRole.STAFF], CORE["technician"],
        _member(member_label),
    )
    return Template(key, label, description, member_label, positions, tuple(teams))


TEMPLATES: dict[str, Template] = {
    t.key: t
    for t in (
        _template(
            "residential", "Residential / apartments", "Apartment societies and residential buildings.", "Resident",
            [
                _pos("society_manager", "Society manager", MembershipRole.MANAGER, MANAGER_PERMS, "Runs the society: requests, bookings, notices and people."),
                CARETAKER,
                _pos("security_guard", "Security guard", MembershipRole.STAFF, {P.REQUESTS_REPORT, P.REQUESTS_VIEW, P.BOOKINGS_REQUEST}, "Reports issues on rounds and sees open requests."),
            ],
            ["Plumbing", "Electrical", "Security", "Cleaning"],
        ),
        _template(
            "hostel", "Student hostel", "Hostels and student housing.", "Student",
            [
                _pos("warden", "Warden", MembershipRole.MANAGER, MANAGER_PERMS, "Runs the hostel: requests, bookings, notices and students."),
                CARETAKER,
            ],
            ["Electrical", "Plumbing", "Housekeeping"],
        ),
        _template(
            "coliving", "Co-living", "Shared houses and co-living spaces.", "Member",
            [
                _pos("community_manager", "Community manager", MembershipRole.MANAGER, MANAGER_PERMS, "Runs the community: requests, bookings, notices and members."),
                _pos("housekeeping_lead", "Housekeeping lead", MembershipRole.STAFF, TECH_PERMS, "Leads housekeeping and works on cleaning jobs."),
            ],
            ["Housekeeping", "Maintenance"],
        ),
        _template(
            "office", "Office", "Offices, coworking and commercial spaces.", "Employee",
            [
                _pos("facility_manager", "Facility manager", MembershipRole.MANAGER, MANAGER_PERMS, "Runs the facility: requests, bookings, notices and people."),
                _pos("front_desk", "Front desk", MembershipRole.STAFF, {P.REQUESTS_REPORT, P.REQUESTS_VIEW, P.BOOKINGS_REQUEST}, "Logs issues for visitors and staff and sees open requests."),
                _pos("it_support", "IT support", MembershipRole.STAFF, TECH_PERMS, "Works on IT requests."),
            ],
            ["IT", "Maintenance", "Housekeeping"],
        ),
        _template(
            "general", "General", "A neutral starting point for any other kind of organization.", "Member",
            [],
            ["Maintenance"],
        ),
    )
}

TYPE_TEMPLATE: dict[str, str] = {
    OrganizationType.RESIDENTIAL.value: "residential",
    OrganizationType.HOSTEL.value: "hostel",
    "COWORKING": "office",
}

DEFAULT_POSITION_FOR_ROLE: dict[MembershipRole, str] = {
    MembershipRole.OWNER: "owner",
    MembershipRole.ORGANIZATION_ADMIN: "co_admin",
    MembershipRole.MANAGER: "manager",
    MembershipRole.STAFF: "technician",
    MembershipRole.RESIDENT: "member",
}


def default_template_key(organization_type) -> str:
    value = organization_type.value if hasattr(organization_type, "value") else str(organization_type)
    return TYPE_TEMPLATE.get(value, "general")


def template_for(organization) -> Template:
    key = getattr(organization, "template_key", None) or default_template_key(organization.organization_type)
    return TEMPLATES.get(key, TEMPLATES["general"])


def position_for(template: Template, role: MembershipRole, position_key: str | None) -> Position:
    """The membership's effective position (compatibility: unknown/mismatched → role default)."""
    role = MembershipRole(role)
    if position_key:
        found = template.position(position_key)
        if found is not None and found.base_role == role:
            return found
    return template.position(DEFAULT_POSITION_FOR_ROLE[role])  # type: ignore[return-value]


def permissions_of(template: Template, role: MembershipRole, position_key: str | None) -> frozenset[Permission]:
    return position_for(template, role, position_key).permissions


def _check_catalog() -> None:
    for template in TEMPLATES.values():
        keys = [p.key for p in template.positions]
        assert len(keys) == len(set(keys)), f"duplicate position key in {template.key}"
        for role, key in DEFAULT_POSITION_FOR_ROLE.items():
            position = template.position(key)
            assert position is not None and position.base_role == role, (template.key, key)
        for position in template.positions:
            assert position.permissions <= ROLE_CEILING[position.base_role], (template.key, position.key)


_check_catalog()
