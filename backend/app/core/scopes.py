"""Building / floor / common-area scopes (Harbour v2, Stage 3).

A *scope* answers "where can this person act?". It belongs to a membership:

* Owner and co-admins always cover the whole organization.
* Residents are not scoped (they only ever see their own requests/bookings).
* Managers and staff cover the whole organization unless rows in
  ``membership_scopes`` narrow it to any mix of common areas, buildings and
  floors. No rows = whole organization (compatibility default).

Where something is:

* a room in a building (or on a floor) is in that building/floor;
* a room in no building is a *common area* (gate, parking, water supply);
* a maintenance request is where its room is; a request with **no room** is
  *unlocated* and only whole-organization people see it (the manager queue).

Every scope decision in the app goes through :class:`Scope` and the helpers
here (``scope_for``, ``covers_room``, ``room_condition``, ``request_condition``)
so that lists, details, writes, notifications, analytics and exports agree.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import and_, false, or_, select, true
from sqlalchemy.orm import Session

from app.db.enums import ADMIN_ROLES, MembershipRole, ScopeKind
from app.db.models import Building, Floor, MaintenanceRequest, MembershipScope, OrganizationMembership, Room

SCOPED_ROLES = frozenset({MembershipRole.MANAGER, MembershipRole.STAFF})


@dataclass(frozen=True)
class Scope:
    whole_organization: bool = True
    common_areas: bool = False
    building_ids: frozenset[int] = field(default_factory=frozenset)
    floor_ids: frozenset[int] = field(default_factory=frozenset)

    # ------------------------------------------------------------ python checks
    def covers_location(self, building_id: int | None, floor_id: int | None, *, located: bool = True,
                        floor_building_id: int | None = None) -> bool:
        if self.whole_organization:
            return True
        if not located:
            return False
        building = building_id if building_id is not None else floor_building_id
        if building is None and floor_id is None:
            return self.common_areas
        if building is not None and building in self.building_ids:
            return True
        return floor_id is not None and floor_id in self.floor_ids

    def covers_room(self, room: Room | None) -> bool:
        if room is None:
            return self.covers_location(None, None, located=False)
        floor_building = room.floor.building_id if room.floor_id is not None and room.floor is not None else None
        return self.covers_location(room.building_id, room.floor_id, floor_building_id=floor_building)

    def includes(self, other: "Scope", floor_buildings: dict[int, int]) -> bool:
        """True when ``other`` is no wider than this scope (no granting beyond your own)."""
        if self.whole_organization:
            return True
        if other.whole_organization:
            return False
        if other.common_areas and not self.common_areas:
            return False
        if not other.building_ids <= self.building_ids:
            return False
        return all(f in self.floor_ids or floor_buildings.get(f) in self.building_ids for f in other.floor_ids)

    # ------------------------------------------------------------ SQL filters
    def room_condition(self):
        """SQL condition on :class:`Room` rows inside this scope."""
        if self.whole_organization:
            return true()
        parts = []
        if self.common_areas:
            parts.append(and_(Room.building_id.is_(None), Room.floor_id.is_(None), Room.block_id.is_(None)))
        if self.building_ids:
            ids = tuple(self.building_ids)
            parts.append(Room.building_id.in_(ids))
            parts.append(Room.floor_id.in_(select(Floor.id).where(Floor.building_id.in_(ids))))
        if self.floor_ids:
            parts.append(Room.floor_id.in_(tuple(self.floor_ids)))
        return or_(*parts) if parts else false()

    def request_condition(self, organization_id: int):
        """SQL condition on :class:`MaintenanceRequest` rows inside this scope."""
        if self.whole_organization:
            return true()
        return MaintenanceRequest.room_id.in_(
            select(Room.id).where(Room.organization_id == organization_id, self.room_condition())
        )

    def building_condition(self):
        """SQL condition on :class:`Building` rows this scope may manage."""
        if self.whole_organization:
            return true()
        return Building.id.in_(tuple(self.building_ids)) if self.building_ids else false()

    def as_dict(self) -> dict:
        return {
            "whole_organization": self.whole_organization,
            "common_areas": self.common_areas,
            "building_ids": sorted(self.building_ids),
            "floor_ids": sorted(self.floor_ids),
        }


WHOLE = Scope(whole_organization=True)


def scope_for(database: Session, membership: OrganizationMembership | None) -> Scope:
    """The membership's working area. Owners, co-admins and residents: whole org."""
    if membership is None:
        return Scope(whole_organization=False)
    if membership.role in ADMIN_ROLES or membership.role not in SCOPED_ROLES:
        return WHOLE
    rows = database.scalars(
        select(MembershipScope).where(MembershipScope.membership_id == membership.id)
    ).all()
    if not rows:
        return WHOLE
    return Scope(
        whole_organization=False,
        common_areas=any(r.kind == ScopeKind.COMMON_AREAS for r in rows),
        building_ids=frozenset(r.building_id for r in rows if r.kind == ScopeKind.BUILDING and r.building_id),
        floor_ids=frozenset(r.floor_id for r in rows if r.kind == ScopeKind.FLOOR and r.floor_id),
    )


def request_room(database: Session, request: MaintenanceRequest) -> Room | None:
    if request.room_id is None:
        return None
    return database.get(Room, request.room_id)


def covers_request(database: Session, scope: Scope, request: MaintenanceRequest) -> bool:
    if scope.whole_organization:
        return True
    return scope.covers_room(request_room(database, request))


def floor_buildings(database: Session, organization_id: int) -> dict[int, int]:
    return dict(
        database.execute(select(Floor.id, Floor.building_id).where(Floor.organization_id == organization_id)).all()
    )


def describe(database: Session, organization_id: int, scope: Scope) -> str:
    if scope.whole_organization:
        return "Whole organization"
    parts: list[str] = []
    if scope.common_areas:
        parts.append("Common areas")
    if scope.building_ids:
        names = database.scalars(
            select(Building.name).where(Building.id.in_(tuple(scope.building_ids))).order_by(Building.name)
        ).all()
        parts.extend(names)
    if scope.floor_ids:
        rows = database.execute(
            select(Floor.floor_number, Floor.floor_label, Building.name)
            .join(Building, Building.id == Floor.building_id)
            .where(Floor.id.in_(tuple(scope.floor_ids)))
            .order_by(Building.name, Floor.floor_number)
        ).all()
        parts.extend(f"{b} · {label or f'Floor {n}'}" for n, label, b in rows)
    return ", ".join(parts) if parts else "No area"


def managers_covering(
    database: Session,
    organization_id: int,
    room: Room | None,
    *,
    exclude_user_id: int | None = None,
) -> list[int]:
    """Active owners/co-admins/managers whose area covers ``room`` (user ids).

    Used for notifications so people aren't told about places they don't run.
    If nobody covers the place, everyone with management authority is told, so
    nothing goes unnoticed.
    """
    from app.db.enums import MANAGEMENT_ROLES, MembershipStatus
    from app.db.models import User

    memberships = database.scalars(
        select(OrganizationMembership)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role.in_(MANAGEMENT_ROLES),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            User.is_active.is_(True),
        )
        .order_by(OrganizationMembership.id)
    ).all()
    candidates = [m for m in memberships if m.user_id != exclude_user_id]
    covering = [m.user_id for m in candidates if scope_for(database, m).covers_room(room)]
    return covering or [m.user_id for m in candidates]
