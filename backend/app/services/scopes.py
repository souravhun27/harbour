"""Setting working areas (Harbour v2, Stage 3).

Rules:
* Only managers and staff have an area; owner/co-admins always cover everything.
* Owner and co-admins set anyone's area. Managers set staff areas only, and
  only inside their own area (nobody grants more than they have).
* Buildings and floors must belong to this organization.
* When someone's area shrinks, their open jobs that fall outside it go back to
  the unassigned queue (status OPEN), with a status-history entry and an audit
  record; nothing disappears. The same happens when a member is deactivated.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.scopes import SCOPED_ROLES, WHOLE, Scope, covers_request, describe, floor_buildings, scope_for
from app.db.enums import ADMIN_ROLES, AssignmentStatus, MembershipRole, MembershipStatus, RequestStatus, ScopeKind
from app.db.models import (
    AuditLog,
    Building,
    Floor,
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    MembershipScope,
    Organization,
    OrganizationMembership,
    User,
)

OPEN_JOB_STATES = (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD)


class ScopeInvalid(Exception):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ScopeTargetNotFound(Exception):
    pass


def scope_view(database: Session, organization_id: int, membership: OrganizationMembership) -> dict[str, Any]:
    scope = scope_for(database, membership)
    return {
        "membership_id": membership.id,
        "role": membership.role.value,
        "scoped": membership.role in SCOPED_ROLES,
        **scope.as_dict(),
        "label": describe(database, organization_id, scope),
    }


def area_options(database: Session, organization_id: int, scope: Scope) -> dict[str, Any]:
    """Buildings and floors the caller may hand out (their own area)."""
    buildings = database.scalars(
        select(Building).where(Building.organization_id == organization_id, Building.is_active.is_(True)).order_by(Building.name)
    ).all()
    floors = database.scalars(
        select(Floor).where(Floor.organization_id == organization_id, Floor.is_active.is_(True)).order_by(Floor.floor_number)
    ).all()
    result = []
    for building in buildings:
        building_ok = scope.whole_organization or building.id in scope.building_ids
        building_floors = [
            {"id": f.id, "label": f.floor_label or f"Floor {f.floor_number}"}
            for f in floors
            if f.building_id == building.id and (building_ok or f.id in scope.floor_ids)
        ]
        if building_ok or building_floors:
            result.append({"id": building.id, "name": building.name, "selectable": building_ok, "floors": building_floors})
    return {
        "can_give_whole_organization": scope.whole_organization,
        "can_give_common_areas": scope.whole_organization or scope.common_areas,
        "buildings": result,
    }


def _requested_scope(
    database: Session,
    organization_id: int,
    whole_organization: bool,
    common_areas: bool,
    building_ids: list[int],
    floor_ids: list[int],
) -> Scope:
    if whole_organization:
        return WHOLE
    buildings = set(building_ids)
    floors = set(floor_ids)
    if buildings:
        found = set(
            database.scalars(
                select(Building.id).where(Building.organization_id == organization_id, Building.id.in_(buildings))
            ).all()
        )
        if found != buildings:
            raise ScopeInvalid("One or more buildings don't belong to this workspace", status_code=422)
    if floors:
        rows = dict(
            database.execute(
                select(Floor.id, Floor.building_id).where(Floor.organization_id == organization_id, Floor.id.in_(floors))
            ).all()
        )
        if set(rows) != floors:
            raise ScopeInvalid("One or more floors don't belong to this workspace", status_code=422)
        floors = {f for f in floors if rows[f] not in buildings}  # a whole building already covers its floors
    if not (common_areas or buildings or floors):
        raise ScopeInvalid("Choose at least one area, or the whole organization", status_code=422)
    return Scope(whole_organization=False, common_areas=common_areas, building_ids=frozenset(buildings), floor_ids=frozenset(floors))


def release_jobs_outside(
    database: Session,
    membership: OrganizationMembership,
    scope: Scope | None,
    actor: User,
    reason: str,
) -> list[int]:
    """End this staff member's open assignments outside ``scope`` (None = all of them)."""
    if membership.role != MembershipRole.STAFF:
        return []
    assignments = database.scalars(
        select(MaintenanceAssignment).where(
            MaintenanceAssignment.organization_id == membership.organization_id,
            MaintenanceAssignment.assigned_staff_membership_id == membership.id,
            MaintenanceAssignment.ended_at.is_(None),
        )
    ).all()
    released: list[int] = []
    now = datetime.now(UTC)
    for assignment in assignments:
        request = database.get(MaintenanceRequest, assignment.maintenance_request_id)
        if request is None or request.status not in OPEN_JOB_STATES:
            continue
        if scope is not None and covers_request(database, scope, request):
            continue
        assignment.status = AssignmentStatus.ENDED
        assignment.ended_at = now
        previous = request.status
        request.status = RequestStatus.OPEN
        database.add(
            MaintenanceRequestStatusHistory(
                organization_id=request.organization_id,
                maintenance_request_id=request.id,
                previous_status=previous,
                new_status=RequestStatus.OPEN,
                actor_user_id=actor.id,
                note=reason,
            )
        )
        released.append(request.id)
    if released:
        database.add(
            AuditLog(
                organization_id=membership.organization_id,
                actor_user_id=actor.id,
                action="JOBS_RETURNED_TO_QUEUE",
                entity_type="ORGANIZATION_MEMBERSHIP",
                entity_id=str(membership.id),
                details={"request_ids": released, "reason": reason},
            )
        )
    return released


def write_scope_rows(database: Session, organization_id: int, membership_id: int, scope: Scope) -> None:
    """Replace a membership's area rows with ``scope`` (no rows = whole organization)."""
    database.execute(delete(MembershipScope).where(MembershipScope.membership_id == membership_id))
    if not scope.whole_organization:
        rows = []
        if scope.common_areas:
            rows.append(MembershipScope(kind=ScopeKind.COMMON_AREAS))
        rows += [MembershipScope(kind=ScopeKind.BUILDING, building_id=b) for b in sorted(scope.building_ids)]
        rows += [MembershipScope(kind=ScopeKind.FLOOR, floor_id=f) for f in sorted(scope.floor_ids)]
        for row in rows:
            row.organization_id = organization_id
            row.membership_id = membership_id
            database.add(row)
    database.flush()


def scope_from_dict(data: dict | None) -> Scope | None:
    if not data:
        return None
    if data.get("whole_organization"):
        return WHOLE
    return Scope(
        whole_organization=False,
        common_areas=bool(data.get("common_areas")),
        building_ids=frozenset(int(b) for b in data.get("building_ids") or []),
        floor_ids=frozenset(int(f) for f in data.get("floor_ids") or []),
    )


def requested_scope(
    database: Session,
    organization_id: int,
    whole_organization: bool,
    common_areas: bool,
    building_ids: list[int],
    floor_ids: list[int],
) -> Scope:
    return _requested_scope(database, organization_id, whole_organization, common_areas, building_ids, floor_ids)


def set_scope(
    database: Session,
    organization: Organization,
    actor_membership: OrganizationMembership,
    actor: User,
    membership_id: int,
    *,
    whole_organization: bool,
    common_areas: bool,
    building_ids: list[int],
    floor_ids: list[int],
) -> dict[str, Any]:
    target = database.get(OrganizationMembership, membership_id)
    if target is None or target.organization_id != organization.id:
        raise ScopeTargetNotFound
    if target.role not in SCOPED_ROLES:
        raise ScopeInvalid("Only managers and staff have a working area")
    if target.status != MembershipStatus.ACTIVE:
        raise ScopeInvalid("Reactivate this member before changing their area")
    if target.user_id == actor.id:
        raise ScopeInvalid("You can't change your own area", status_code=403)
    actor_is_admin = actor_membership.role in ADMIN_ROLES
    if target.role == MembershipRole.MANAGER and not actor_is_admin:
        raise ScopeInvalid("Only the owner or a co-admin can change a manager's area", status_code=403)
    requested = _requested_scope(database, organization.id, whole_organization, common_areas, building_ids, floor_ids)
    actor_scope = scope_for(database, actor_membership)
    if not actor_scope.includes(requested, floor_buildings(database, organization.id)):
        raise ScopeInvalid("You can't give an area outside your own", status_code=403)
    previous = scope_for(database, target)

    write_scope_rows(database, organization.id, target.id, requested)
    released = release_jobs_outside(database, target, requested, actor, "Moved to the unassigned queue: outside the new working area")
    database.add(
        AuditLog(
            organization_id=organization.id,
            actor_user_id=actor.id,
            action="SCOPE_CHANGED",
            entity_type="ORGANIZATION_MEMBERSHIP",
            entity_id=str(target.id),
            details={"from": previous.as_dict(), "to": requested.as_dict(), "jobs_returned": released},
        )
    )
    database.commit()
    return {**scope_view(database, organization.id, target), "jobs_returned_to_queue": released}
