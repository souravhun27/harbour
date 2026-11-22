"""Teams and simple routing (Harbour v2, Stage 4).

Routing
-------
When a request is created (by a member, a manager or the public QR form), or its
category/room changes while nobody is assigned, :func:`route_request` picks a
team from the organization's routing rules:

1. only rules whose category matches (case-insensitive) and whose team is active;
2. a rule for the request's building beats a rule for any building;
3. then the lower ``priority`` number, then the older rule.

No matching rule → no team → the manager queue (exactly today's behaviour).
If the chosen team has ``auto_assign`` on, the request goes to the least-busy
active team member whose working area covers it; if nobody fits, it waits in
the team queue. Every routing decision is written to the audit log.

Guardrails
----------
* Owner / co-admins create teams and rules; managers add and remove staff
  (only staff whose area sits inside their own).
* Removing someone from a team returns their open jobs for that team to the
  team queue; closing a team returns its unassigned requests to the manager
  queue. Nothing disappears.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.positions import template_for
from app.core.scopes import covers_request, floor_buildings, request_room, scope_for
from app.db.enums import (
    ADMIN_ROLES,
    AssignmentStatus,
    MembershipRole,
    MembershipStatus,
    RequestStatus,
)
from app.db.models import (
    AuditLog,
    Building,
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    RoutingRule,
    Team,
    TeamMember,
    User,
)

OPEN_WORK = (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD)

# Which request categories each template team takes by default.
DEFAULT_TEAM_CATEGORIES: dict[str, tuple[str, ...]] = {
    "Plumbing": ("PLUMBING",),
    "Electrical": ("ELECTRICAL",),
    "Security": ("SECURITY", "SAFETY"),
    "Cleaning": ("CLEANING",),
    "Housekeeping": ("CLEANING",),
    "IT": ("IT",),
    "Maintenance": ("GENERAL", "PLUMBING", "ELECTRICAL", "CARPENTRY", "HVAC", "APPLIANCE"),
}


class TeamInvalid(Exception):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class TeamNotFound(Exception):
    pass


# ---------------------------------------------------------------- helpers
def _audit(database: Session, organization_id: int, actor_id: int | None, action: str, entity_type: str, entity_id: Any, details: dict) -> None:
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details,
        )
    )


def _team(database: Session, organization_id: int, team_id: int) -> Team:
    team = database.get(Team, team_id)
    if team is None or team.organization_id != organization_id:
        raise TeamNotFound
    return team


def _request_building(database: Session, request: MaintenanceRequest) -> int | None:
    room = request_room(database, request)
    if room is None:
        return None
    if room.building_id is not None:
        return room.building_id
    return room.floor.building_id if room.floor_id is not None and room.floor is not None else None


def _current_assignment(database: Session, request: MaintenanceRequest) -> MaintenanceAssignment | None:
    return database.scalar(
        select(MaintenanceAssignment).where(
            MaintenanceAssignment.maintenance_request_id == request.id,
            MaintenanceAssignment.ended_at.is_(None),
        )
    )


def team_ids_of(database: Session, membership: OrganizationMembership) -> list[int]:
    return list(
        database.scalars(
            select(TeamMember.team_id)
            .join(Team, Team.id == TeamMember.team_id)
            .where(TeamMember.membership_id == membership.id, Team.is_active.is_(True))
        ).all()
    )


# ---------------------------------------------------------------- routing
def matching_team(database: Session, request: MaintenanceRequest) -> Team | None:
    category = (request.category or "").strip().upper()
    building_id = _request_building(database, request)
    rules = database.scalars(
        select(RoutingRule)
        .join(Team, Team.id == RoutingRule.team_id)
        .where(
            RoutingRule.organization_id == request.organization_id,
            RoutingRule.category == category,
            Team.is_active.is_(True),
        )
    ).all()
    candidates = [r for r in rules if r.building_id is None or r.building_id == building_id]
    if not candidates:
        return None
    best = sorted(candidates, key=lambda r: (r.building_id is None, r.priority, r.id))[0]
    return database.get(Team, best.team_id)


def _least_busy_member(database: Session, team: Team, request: MaintenanceRequest) -> OrganizationMembership | None:
    members = database.scalars(
        select(OrganizationMembership)
        .join(TeamMember, TeamMember.membership_id == OrganizationMembership.id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            TeamMember.team_id == team.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role == MembershipRole.STAFF,
            User.is_active.is_(True),
        )
        .order_by(OrganizationMembership.id)
    ).all()
    eligible = [m for m in members if covers_request(database, scope_for(database, m), request)]
    if not eligible:
        return None

    def workload(member: OrganizationMembership) -> int:
        return int(
            database.scalar(
                select(func.count(MaintenanceAssignment.id)).where(
                    MaintenanceAssignment.assigned_staff_membership_id == member.id,
                    MaintenanceAssignment.ended_at.is_(None),
                )
            )
            or 0
        )

    return sorted(eligible, key=lambda m: (workload(m), m.id))[0]


def route_request(database: Session, request: MaintenanceRequest, actor_user_id: int | None) -> dict[str, Any]:
    """Pick the team (and maybe the assignee) for an open, unassigned request.

    The caller commits. Returns a small summary used by tests and the API.
    """
    if request.status != RequestStatus.OPEN or _current_assignment(database, request) is not None:
        return {"team_id": request.team_id, "assigned_membership_id": None, "skipped": True}
    team = matching_team(database, request)
    previous_team = request.team_id
    request.team_id = team.id if team else None
    result: dict[str, Any] = {"team_id": request.team_id, "assigned_membership_id": None, "skipped": False}
    details: dict[str, Any] = {"category": request.category, "from_team_id": previous_team, "team_id": request.team_id}
    if team is not None and team.auto_assign:
        member = _least_busy_member(database, team, request)
        if member is not None:
            assignment = MaintenanceAssignment(
                organization_id=request.organization_id,
                maintenance_request_id=request.id,
                assigned_staff_membership_id=member.id,
                assigned_by_user_id=None,
                status=AssignmentStatus.ACTIVE,
            )
            database.add(assignment)
            request.status = RequestStatus.ASSIGNED
            database.add(
                MaintenanceRequestStatusHistory(
                    organization_id=request.organization_id,
                    maintenance_request_id=request.id,
                    previous_status=RequestStatus.OPEN,
                    new_status=RequestStatus.ASSIGNED,
                    actor_user_id=None,
                    note=f"Auto-assigned by routing to the {team.name} team",
                )
            )
            database.flush()
            from app.services.announcements import notify_maintenance_assignment

            notify_maintenance_assignment(database, request, assignment.id, member.user_id, actor_user_id or 0, reassigned=False)
            result["assigned_membership_id"] = member.id
            details["auto_assigned_membership_id"] = member.id
        else:
            details["auto_assign"] = "nobody available; waiting in team queue"
    _audit(database, request.organization_id, actor_user_id, "REQUEST_ROUTED", "MAINTENANCE_REQUEST", request.id, details)
    database.flush()
    return result


# ---------------------------------------------------------------- views
def team_view(database: Session, team: Team) -> dict[str, Any]:
    members = database.execute(
        select(TeamMember.membership_id, User.full_name, OrganizationMembership.status)
        .join(OrganizationMembership, OrganizationMembership.id == TeamMember.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(TeamMember.team_id == team.id)
        .order_by(User.full_name)
    ).all()
    rules = database.execute(
        select(RoutingRule, Building.name)
        .outerjoin(Building, Building.id == RoutingRule.building_id)
        .where(RoutingRule.team_id == team.id)
        .order_by(RoutingRule.priority, RoutingRule.id)
    ).all()
    waiting = int(
        database.scalar(
            select(func.count(MaintenanceRequest.id)).where(
                MaintenanceRequest.team_id == team.id, MaintenanceRequest.status == RequestStatus.OPEN
            )
        )
        or 0
    )
    return {
        "id": team.id,
        "name": team.name,
        "is_active": team.is_active,
        "auto_assign": team.auto_assign,
        "waiting_requests": waiting,
        "members": [
            {"membership_id": mid, "full_name": name, "status": status.value} for mid, name, status in members
        ],
        "rules": [
            {
                "id": rule.id,
                "category": rule.category,
                "building_id": rule.building_id,
                "building_name": building_name,
                "priority": rule.priority,
            }
            for rule, building_name in rules
        ],
    }


def list_teams(database: Session, organization: Organization) -> dict[str, Any]:
    teams = database.scalars(
        select(Team).where(Team.organization_id == organization.id).order_by(Team.is_active.desc(), Team.name)
    ).all()
    unrouted = int(
        database.scalar(
            select(func.count(MaintenanceRequest.id)).where(
                MaintenanceRequest.organization_id == organization.id,
                MaintenanceRequest.team_id.is_(None),
                MaintenanceRequest.status == RequestStatus.OPEN,
            )
        )
        or 0
    )
    template = template_for(organization)
    existing = {t.name.lower() for t in teams}
    return {
        "teams": [team_view(database, t) for t in teams],
        "manager_queue_waiting": unrouted,
        "template_teams_missing": [name for name in template.default_teams if name.lower() not in existing],
    }


def my_teams(database: Session, membership: OrganizationMembership) -> list[dict[str, Any]]:
    ids = team_ids_of(database, membership)
    teams = database.scalars(select(Team).where(Team.id.in_(ids)).order_by(Team.name)).all() if ids else []
    return [{"id": t.id, "name": t.name} for t in teams]


# ---------------------------------------------------------------- admin: teams & rules
def create_team(database: Session, organization: Organization, actor: User, name: str, auto_assign: bool) -> dict[str, Any]:
    clean = " ".join(name.split())
    if not clean:
        raise TeamInvalid("Give the team a name", status_code=422)
    team = Team(organization_id=organization.id, name=clean, auto_assign=auto_assign)
    database.add(team)
    try:
        database.flush()
    except IntegrityError as error:
        database.rollback()
        raise TeamInvalid("A team with this name already exists") from error
    _audit(database, organization.id, actor.id, "TEAM_CREATED", "TEAM", team.id, {"name": clean})
    database.commit()
    return team_view(database, team)


def update_team(
    database: Session,
    organization: Organization,
    actor: User,
    team_id: int,
    *,
    name: str | None,
    auto_assign: bool | None,
    is_active: bool | None,
) -> dict[str, Any]:
    team = _team(database, organization.id, team_id)
    changes: dict[str, Any] = {}
    if name is not None:
        clean = " ".join(name.split())
        if not clean:
            raise TeamInvalid("Give the team a name", status_code=422)
        changes["name"] = [team.name, clean]
        team.name = clean
    if auto_assign is not None:
        changes["auto_assign"] = [team.auto_assign, auto_assign]
        team.auto_assign = auto_assign
    if is_active is not None and is_active != team.is_active:
        changes["is_active"] = [team.is_active, is_active]
        team.is_active = is_active
        if not is_active:
            # Closing a team: its waiting requests go back to the manager queue.
            waiting = database.scalars(
                select(MaintenanceRequest).where(
                    MaintenanceRequest.team_id == team.id, MaintenanceRequest.status == RequestStatus.OPEN
                )
            ).all()
            for request in waiting:
                request.team_id = None
            changes["returned_to_manager_queue"] = [r.id for r in waiting]
    try:
        database.flush()
    except IntegrityError as error:
        database.rollback()
        raise TeamInvalid("A team with this name already exists") from error
    _audit(database, organization.id, actor.id, "TEAM_UPDATED", "TEAM", team.id, changes)
    database.commit()
    return team_view(database, team)


def add_rule(
    database: Session,
    organization: Organization,
    actor: User,
    team_id: int,
    category: str,
    building_id: int | None,
    priority: int,
) -> dict[str, Any]:
    team = _team(database, organization.id, team_id)
    clean = category.strip().upper()
    if not clean:
        raise TeamInvalid("Choose a category", status_code=422)
    if building_id is not None:
        building = database.get(Building, building_id)
        if building is None or building.organization_id != organization.id:
            raise TeamInvalid("That building isn't in this workspace", status_code=422)
    duplicate = database.scalar(
        select(RoutingRule.id).where(
            RoutingRule.organization_id == organization.id,
            RoutingRule.category == clean,
            RoutingRule.building_id.is_(None) if building_id is None else RoutingRule.building_id == building_id,
            RoutingRule.team_id == team.id,
        )
    )
    if duplicate is not None:
        raise TeamInvalid("This rule already exists")
    rule = RoutingRule(organization_id=organization.id, team_id=team.id, category=clean, building_id=building_id, priority=priority)
    database.add(rule)
    database.flush()
    _audit(database, organization.id, actor.id, "ROUTING_RULE_ADDED", "ROUTING_RULE", rule.id, {"team_id": team.id, "category": clean, "building_id": building_id, "priority": priority})
    database.commit()
    return team_view(database, team)


def delete_rule(database: Session, organization: Organization, actor: User, rule_id: int) -> dict[str, Any]:
    rule = database.get(RoutingRule, rule_id)
    if rule is None or rule.organization_id != organization.id:
        raise TeamNotFound
    team = _team(database, organization.id, rule.team_id)
    _audit(database, organization.id, actor.id, "ROUTING_RULE_REMOVED", "ROUTING_RULE", rule.id, {"team_id": team.id, "category": rule.category, "building_id": rule.building_id})
    database.delete(rule)
    database.commit()
    return team_view(database, team)


def add_template_teams(database: Session, organization: Organization, actor: User) -> dict[str, Any]:
    """Create the template's default teams that don't exist yet, with default rules.

    A category already routed by a rule (from any team) is not routed again.
    """
    template = template_for(organization)
    existing = {t.name.lower(): t for t in database.scalars(select(Team).where(Team.organization_id == organization.id)).all()}
    routed = set(database.scalars(select(RoutingRule.category).where(RoutingRule.organization_id == organization.id, RoutingRule.building_id.is_(None))).all())
    created = []
    for name in template.default_teams:
        if name.lower() in existing:
            continue
        team = Team(organization_id=organization.id, name=name)
        database.add(team)
        database.flush()
        created.append(name)
        for category in DEFAULT_TEAM_CATEGORIES.get(name, ()):
            if category in routed:
                continue
            database.add(RoutingRule(organization_id=organization.id, team_id=team.id, category=category, priority=100))
            routed.add(category)
    _audit(database, organization.id, actor.id, "TEMPLATE_TEAMS_ADDED", "ORGANIZATION", organization.id, {"teams": created, "template": template.key})
    database.commit()
    return list_teams(database, organization)


# ---------------------------------------------------------------- members
def _staff_target(database: Session, organization: Organization, membership_id: int) -> OrganizationMembership:
    target = database.get(OrganizationMembership, membership_id)
    if target is None or target.organization_id != organization.id:
        raise TeamNotFound
    if target.role != MembershipRole.STAFF:
        raise TeamInvalid("Only staff members join teams")
    return target


def _check_manager_reach(database: Session, organization: Organization, actor_membership: OrganizationMembership, target: OrganizationMembership) -> None:
    if actor_membership.role in ADMIN_ROLES:
        return
    if not scope_for(database, actor_membership).includes(scope_for(database, target), floor_buildings(database, organization.id)):
        raise TeamInvalid("This person works outside your area", status_code=403)


def add_member(database: Session, organization: Organization, actor_membership: OrganizationMembership, actor: User, team_id: int, membership_id: int) -> dict[str, Any]:
    team = _team(database, organization.id, team_id)
    if not team.is_active:
        raise TeamInvalid("This team is closed")
    target = _staff_target(database, organization, membership_id)
    if target.status != MembershipStatus.ACTIVE:
        raise TeamInvalid("Reactivate this member first")
    _check_manager_reach(database, organization, actor_membership, target)
    exists = database.scalar(select(TeamMember.id).where(TeamMember.team_id == team.id, TeamMember.membership_id == target.id))
    if exists is not None:
        raise TeamInvalid("Already on this team")
    database.add(TeamMember(organization_id=organization.id, team_id=team.id, membership_id=target.id))
    _audit(database, organization.id, actor.id, "TEAM_MEMBER_ADDED", "TEAM", team.id, {"membership_id": target.id})
    database.commit()
    return team_view(database, team)


def remove_member(database: Session, organization: Organization, actor_membership: OrganizationMembership, actor: User, team_id: int, membership_id: int) -> dict[str, Any]:
    team = _team(database, organization.id, team_id)
    row = database.scalar(select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.membership_id == membership_id))
    if row is None:
        raise TeamNotFound
    target = database.get(OrganizationMembership, membership_id)
    _check_manager_reach(database, organization, actor_membership, target)
    # Their open jobs for this team go back to the team queue.
    released = []
    now = datetime.now(UTC)
    for assignment in database.scalars(
        select(MaintenanceAssignment).where(
            MaintenanceAssignment.assigned_staff_membership_id == membership_id,
            MaintenanceAssignment.ended_at.is_(None),
        )
    ).all():
        request = database.get(MaintenanceRequest, assignment.maintenance_request_id)
        if request is None or request.team_id != team.id or request.status not in OPEN_WORK:
            continue
        assignment.status = AssignmentStatus.ENDED
        assignment.ended_at = now
        previous = request.status
        request.status = RequestStatus.OPEN
        database.add(
            MaintenanceRequestStatusHistory(
                organization_id=organization.id,
                maintenance_request_id=request.id,
                previous_status=previous,
                new_status=RequestStatus.OPEN,
                actor_user_id=actor.id,
                note=f"Back to the {team.name} team queue: assignee left the team",
            )
        )
        released.append(request.id)
    database.delete(row)
    _audit(database, organization.id, actor.id, "TEAM_MEMBER_REMOVED", "TEAM", team.id, {"membership_id": membership_id, "jobs_returned_to_team_queue": released})
    database.commit()
    return {**team_view(database, team), "jobs_returned_to_team_queue": released}


# ---------------------------------------------------------------- per-request
def set_request_team(database: Session, organization: Organization, actor: User, request: MaintenanceRequest, team_id: int | None) -> None:
    """Manager override: move a request to a team, or to the manager queue (None)."""
    if team_id is not None:
        team = _team(database, organization.id, team_id)
        if not team.is_active:
            raise TeamInvalid("This team is closed")
    previous = request.team_id
    request.team_id = team_id
    _audit(database, organization.id, actor.id, "REQUEST_TEAM_CHANGED", "MAINTENANCE_REQUEST", request.id, {"from_team_id": previous, "team_id": team_id})


def team_names(database: Session, team_ids: set[int]) -> dict[int, str]:
    if not team_ids:
        return {}
    return dict(database.execute(select(Team.id, Team.name).where(Team.id.in_(tuple(team_ids)))).all())


def route_waiting_requests(database: Session, organization: Organization, actor: User) -> dict[str, Any]:
    """Route the backlog: open, unassigned requests that have no team yet.

    Useful right after teams and rules are set up, since routing otherwise only
    runs for new requests. Requests no rule matches stay in the manager queue.
    """
    waiting = database.scalars(
        select(MaintenanceRequest)
        .where(
            MaintenanceRequest.organization_id == organization.id,
            MaintenanceRequest.status == RequestStatus.OPEN,
            MaintenanceRequest.team_id.is_(None),
        )
        .order_by(MaintenanceRequest.created_at, MaintenanceRequest.id)
    ).all()
    routed = assigned = 0
    for request in waiting:
        result = route_request(database, request, actor.id)
        if result.get("team_id"):
            routed += 1
        if result.get("assigned_membership_id"):
            assigned += 1
    _audit(database, organization.id, actor.id, "WAITING_REQUESTS_ROUTED", "ORGANIZATION", organization.id,
           {"checked": len(waiting), "routed": routed, "auto_assigned": assigned})
    database.commit()
    return {
        "checked": len(waiting),
        "routed": routed,
        "auto_assigned": assigned,
        "still_in_manager_queue": len(waiting) - routed,
        **list_teams(database, organization),
    }
