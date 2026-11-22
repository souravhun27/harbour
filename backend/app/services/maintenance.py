from datetime import UTC, datetime

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.scopes import covers_request, scope_for
from app.services.teams import route_request, team_ids_of, team_names
from app.db.enums import (
    MANAGEMENT_ROLES,
    AssetStatus,
    AssignmentStatus,
    MembershipRole,
    MembershipStatus,
    Priority,
    RequestStatus,
)
from app.db.models import (
    Asset,
    Block,
    Building,
    Floor,
    MaintenanceAssignment,
    MaintenanceIssue,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    Room,
    User,
    WorkNote,
)
from app.services.announcements import (
    notify_maintenance_assignment,
    notify_maintenance_status,
)
from app.schemas.maintenance import (
    MaintenanceAssignmentView,
    MaintenanceAssignmentHistoryView,
    MaintenanceIssueView,
    MaintenanceRequestCreate,
    MaintenanceRequestPatch,
    MaintenanceRequestSummaryView,
    MaintenanceRequestView,
    RoomHierarchyInfo,
    RoomOnCallView,
    StatusHistoryView,
    WorkNoteView,
)


class MaintenanceNotFound(Exception):
    pass


class MaintenanceForbidden(Exception):
    pass


class MaintenanceConflict(Exception):
    pass


_TRANSITIONS = {
    RequestStatus.OPEN: {RequestStatus.ASSIGNED, RequestStatus.CANCELLED},
    RequestStatus.ASSIGNED: {
        RequestStatus.IN_PROGRESS,
        RequestStatus.OPEN,
        RequestStatus.CANCELLED,
    },
    RequestStatus.IN_PROGRESS: {
        RequestStatus.ON_HOLD,
        RequestStatus.COMPLETED,
        RequestStatus.CANCELLED,
    },
    RequestStatus.ON_HOLD: {RequestStatus.IN_PROGRESS, RequestStatus.CANCELLED},
    RequestStatus.COMPLETED: set(),
    RequestStatus.CANCELLED: set(),
}


def _active_membership(
    database: Session, user: User, organization_id: int
) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership)
        .join(Organization)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
        )
    )
    if membership is None:
        raise MaintenanceNotFound
    return membership


def _get_request(
    database: Session, organization_id: int, request_id: int, *, lock: bool = False
) -> MaintenanceRequest:
    query = select(MaintenanceRequest).where(
        MaintenanceRequest.organization_id == organization_id,
        MaintenanceRequest.id == request_id,
        MaintenanceRequest.organization.has(Organization.is_active.is_(True)),
    )
    if lock:
        query = query.with_for_update()
    request = database.scalar(query)
    if request is None:
        raise MaintenanceNotFound
    return request


def _current_assignment(
    database: Session, request: MaintenanceRequest, *, lock: bool = False
) -> MaintenanceAssignment | None:
    query = select(MaintenanceAssignment).where(
        MaintenanceAssignment.organization_id == request.organization_id,
        MaintenanceAssignment.maintenance_request_id == request.id,
        MaintenanceAssignment.ended_at.is_(None),
    )
    if lock:
        query = query.with_for_update()
    return database.scalar(query)


def _is_assigned_staff(
    database: Session,
    request: MaintenanceRequest,
    membership: OrganizationMembership,
) -> bool:
    assignment = _current_assignment(database, request)
    return assignment is not None and assignment.assigned_staff_membership_id == membership.id


def _assert_in_scope(
    database: Session,
    request: MaintenanceRequest,
    membership: OrganizationMembership,
) -> None:
    """v2 stage 3: managers only reach requests inside their working area."""
    if membership.role in MANAGEMENT_ROLES and not covers_request(
        database, scope_for(database, membership), request
    ):
        raise MaintenanceNotFound


def _assert_visible(
    database: Session,
    request: MaintenanceRequest,
    user: User,
    membership: OrganizationMembership,
) -> None:
    if membership.role in MANAGEMENT_ROLES:
        _assert_in_scope(database, request, membership)
        return
    if membership.role == MembershipRole.RESIDENT and request.created_by == user.id:
        return
    if membership.role == MembershipRole.STAFF and _is_assigned_staff(
        database, request, membership
    ):
        return
    if (
        membership.role == MembershipRole.STAFF
        and request.status == RequestStatus.OPEN
        and request.team_id is not None
        and request.team_id in team_ids_of(database, membership)
        and covers_request(database, scope_for(database, membership), request)
    ):
        return  # v2 stage 4: in my team queue
    if membership.role == MembershipRole.STAFF and request.status in {
        RequestStatus.COMPLETED,
        RequestStatus.CANCELLED,
    }:
        historical_assignment = database.scalar(
            select(MaintenanceAssignment.id)
            .where(
                MaintenanceAssignment.organization_id == request.organization_id,
                MaintenanceAssignment.maintenance_request_id == request.id,
                MaintenanceAssignment.assigned_staff_membership_id == membership.id,
                MaintenanceAssignment.status
                == (
                    AssignmentStatus.COMPLETED
                    if request.status == RequestStatus.COMPLETED
                    else AssignmentStatus.ENDED
                ),
            )
            .limit(1)
        )
        if historical_assignment is not None:
            return
    raise MaintenanceNotFound


def _validate_related_objects(
    database: Session,
    organization_id: int,
    room_id: int | None,
    asset_id: int | None,
) -> tuple[int | None, int | None]:
    if room_id is not None:
        room = database.scalar(
            select(Room).where(
                Room.id == room_id,
                Room.organization_id == organization_id,
                Room.is_active.is_(True),
            )
        )
        if room is None:
            raise MaintenanceNotFound
    if asset_id is not None:
        asset = database.scalar(
            select(Asset).where(
                Asset.id == asset_id,
                Asset.organization_id == organization_id,
                Asset.asset_status != AssetStatus.RETIRED,
            )
        )
        if asset is None:
            raise MaintenanceNotFound
        if asset.room_id is not None:
            if room_id is not None and room_id != asset.room_id:
                raise MaintenanceConflict
            if room_id is None:
                room = database.scalar(
                    select(Room).where(
                        Room.id == asset.room_id,
                        Room.organization_id == organization_id,
                        Room.is_active.is_(True),
                    )
                )
                if room is None:
                    raise MaintenanceNotFound
            room_id = asset.room_id
    return room_id, asset_id


def _record_transition(
    database: Session,
    request: MaintenanceRequest,
    actor: User,
    target: RequestStatus,
    note: str | None = None,
) -> None:
    if target not in _TRANSITIONS[request.status]:
        raise MaintenanceConflict
    previous = request.status
    request.status = target
    request.completed_at = datetime.now(UTC) if target == RequestStatus.COMPLETED else None
    database.add(
        MaintenanceRequestStatusHistory(
            organization_id=request.organization_id,
            maintenance_request_id=request.id,
            previous_status=previous,
            new_status=target,
            actor_user_id=actor.id,
            note=note,
        )
    )


def _commit(database: Session) -> None:
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise MaintenanceConflict from exc


def create_request(
    database: Session,
    organization_id: int,
    user: User,
    payload: MaintenanceRequestCreate,
) -> MaintenanceRequest:
    membership = _active_membership(database, user, organization_id)
    if membership.role not in {MembershipRole.RESIDENT, *MANAGEMENT_ROLES}:
        raise MaintenanceForbidden
    if membership.role == MembershipRole.RESIDENT and payload.priority != Priority.MEDIUM:
        raise MaintenanceForbidden
    room_id, asset_id = _validate_related_objects(
        database, organization_id, payload.room_id, payload.asset_id
    )
    if membership.role in MANAGEMENT_ROLES:
        manager_scope = scope_for(database, membership)
        if not manager_scope.covers_room(database.get(Room, room_id) if room_id else None):
            raise MaintenanceForbidden
    request = MaintenanceRequest(
        organization_id=organization_id,
        created_by=user.id,
        room_id=room_id,
        asset_id=asset_id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        priority=payload.priority,
        status=RequestStatus.OPEN,
    )
    database.add(request)
    database.flush()
    for item in payload.issues:
        database.add(
            MaintenanceIssue(
                organization_id=organization_id,
                maintenance_request_id=request.id,
                title=item.title,
                description=item.description,
                category=item.category,
                priority=item.priority,
                status=RequestStatus.OPEN,
            )
        )
    database.add(
        MaintenanceRequestStatusHistory(
            organization_id=organization_id,
            maintenance_request_id=request.id,
            previous_status=None,
            new_status=RequestStatus.OPEN,
            actor_user_id=user.id,
            note="Request created",
        )
    )
    database.flush()
    # v2 stage 4: pick the team (and maybe the assignee) for the new request.
    route_request(database, request, user.id)
    _commit(database)
    database.refresh(request)
    return request


def list_requests(
    database: Session,
    organization_id: int,
    user: User,
    *,
    request_status: RequestStatus | None,
    status_group: str | None,
    assignment_scope: str | None,
    priority: Priority | None,
    category: str | None,
    search: str | None,
    room_id: int | None,
    asset_id: int | None,
    created_from: datetime | None,
    created_to: datetime | None,
    completed_from: datetime | None,
    completed_to: datetime | None,
    assigned_staff_id: int | None,
    sort: str,
    limit: int,
    offset: int,
    team_id: int | None = None,
    unrouted: bool = False,
) -> tuple[list[MaintenanceRequest], int]:
    membership = _active_membership(database, user, organization_id)
    if (
        membership.role != MembershipRole.STAFF
        and (assignment_scope is not None or completed_from is not None or completed_to is not None)
    ):
        raise MaintenanceForbidden
    conditions = [MaintenanceRequest.organization_id == organization_id]
    if membership.role == MembershipRole.RESIDENT:
        conditions.append(MaintenanceRequest.created_by == user.id)
    elif membership.role == MembershipRole.STAFF:
        scope = assignment_scope or "active"
        if scope == "team":
            # v2 stage 4: unassigned requests of my teams inside my working area.
            my_team_ids = team_ids_of(database, membership)
            conditions.extend(
                (
                    MaintenanceRequest.status == RequestStatus.OPEN,
                    MaintenanceRequest.team_id.in_(my_team_ids or [-1]),
                    scope_for(database, membership).request_condition(organization_id),
                )
            )
        elif scope == "history":
            conditions.extend(
                (
                    MaintenanceRequest.status.in_(
                        (RequestStatus.COMPLETED, RequestStatus.CANCELLED)
                    ),
                    exists().where(
                        MaintenanceAssignment.organization_id == organization_id,
                        MaintenanceAssignment.maintenance_request_id
                        == MaintenanceRequest.id,
                        MaintenanceAssignment.assigned_staff_membership_id
                        == membership.id,
                        or_(
                            and_(
                                MaintenanceRequest.status == RequestStatus.COMPLETED,
                                MaintenanceAssignment.status
                                == AssignmentStatus.COMPLETED,
                            ),
                            and_(
                                MaintenanceRequest.status == RequestStatus.CANCELLED,
                                MaintenanceAssignment.status == AssignmentStatus.ENDED,
                            ),
                        ),
                    ),
                )
            )
        else:
            conditions.extend(
                (
                    MaintenanceRequest.status.in_(
                        (
                            RequestStatus.ASSIGNED,
                            RequestStatus.IN_PROGRESS,
                            RequestStatus.ON_HOLD,
                        )
                    ),
                    exists().where(
                        MaintenanceAssignment.organization_id == organization_id,
                        MaintenanceAssignment.maintenance_request_id
                        == MaintenanceRequest.id,
                        MaintenanceAssignment.assigned_staff_membership_id
                        == membership.id,
                        MaintenanceAssignment.ended_at.is_(None),
                    ),
                )
            )
        if assigned_staff_id is not None and assigned_staff_id != membership.id:
            raise MaintenanceNotFound
    else:
        # v2 stage 3: managers list only requests inside their working area.
        conditions.append(scope_for(database, membership).request_condition(organization_id))
        # v2 stage 4: filter by team, or the manager queue (no team).
        if team_id is not None:
            conditions.append(MaintenanceRequest.team_id == team_id)
        if unrouted:
            conditions.append(MaintenanceRequest.team_id.is_(None))
    if request_status is not None:
        conditions.append(MaintenanceRequest.status == request_status)
    if status_group == "active":
        conditions.append(
            MaintenanceRequest.status.in_(
                (
                    RequestStatus.OPEN,
                    RequestStatus.ASSIGNED,
                    RequestStatus.IN_PROGRESS,
                    RequestStatus.ON_HOLD,
                )
            )
        )
    elif status_group == "completed":
        conditions.append(MaintenanceRequest.status == RequestStatus.COMPLETED)
    elif status_group == "cancelled":
        conditions.append(MaintenanceRequest.status == RequestStatus.CANCELLED)
    if priority is not None:
        conditions.append(MaintenanceRequest.priority == priority)
    if category is not None:
        conditions.append(MaintenanceRequest.category == category)
    if search is not None:
        term = search.strip()
        conditions.append(
            or_(
                MaintenanceRequest.title.ilike(f"%{term}%"),
                MaintenanceRequest.description.ilike(f"%{term}%"),
                MaintenanceRequest.category.ilike(f"%{term}%"),
            )
        )
    if room_id is not None:
        conditions.append(MaintenanceRequest.room_id == room_id)
    if asset_id is not None:
        conditions.append(MaintenanceRequest.asset_id == asset_id)
    if created_from is not None:
        conditions.append(MaintenanceRequest.created_at >= created_from)
    if created_to is not None:
        conditions.append(MaintenanceRequest.created_at <= created_to)
    if completed_from is not None:
        conditions.append(MaintenanceRequest.completed_at >= completed_from)
    if completed_to is not None:
        conditions.append(MaintenanceRequest.completed_at <= completed_to)
    if assigned_staff_id is not None:
        conditions.append(
            exists().where(
                MaintenanceAssignment.organization_id == organization_id,
                MaintenanceAssignment.maintenance_request_id == MaintenanceRequest.id,
                MaintenanceAssignment.assigned_staff_membership_id == assigned_staff_id,
                MaintenanceAssignment.ended_at.is_(None),
            )
        )
    filter_clause = and_(*conditions)
    total = int(
        database.scalar(
            select(func.count(MaintenanceRequest.id)).where(filter_clause)
        )
        or 0
    )
    ordering = {
        "created_asc": (MaintenanceRequest.created_at.asc(), MaintenanceRequest.id.asc()),
        "created_desc": (MaintenanceRequest.created_at.desc(), MaintenanceRequest.id.desc()),
        "updated_desc": (MaintenanceRequest.updated_at.desc(), MaintenanceRequest.id.desc()),
    }[sort]
    requests = database.scalars(
        select(MaintenanceRequest)
        .where(filter_clause, MaintenanceRequest.organization.has(Organization.is_active.is_(True)))
        .order_by(*ordering)
        .offset(offset)
        .limit(limit)
    ).all()
    return list(requests), total


def get_request(
    database: Session, organization_id: int, request_id: int, user: User
) -> MaintenanceRequest:
    membership = _active_membership(database, user, organization_id)
    request = _get_request(database, organization_id, request_id)
    _assert_visible(database, request, user, membership)
    return request


def update_request(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    payload: MaintenanceRequestPatch,
) -> MaintenanceRequest:
    membership = _active_membership(database, user, organization_id)
    request = _get_request(database, organization_id, request_id, lock=True)
    if membership.role == MembershipRole.RESIDENT:
        if request.created_by != user.id or request.status != RequestStatus.OPEN:
            raise MaintenanceForbidden
        if "priority" in payload.model_fields_set:
            raise MaintenanceForbidden
    elif membership.role in MANAGEMENT_ROLES:
        _assert_in_scope(database, request, membership)
        if request.status in {RequestStatus.COMPLETED, RequestStatus.CANCELLED}:
            raise MaintenanceConflict
    else:
        raise MaintenanceForbidden
    updates = payload.model_dump(exclude_unset=True)
    room_id = updates.get("room_id", request.room_id)
    asset_id = updates.get("asset_id", request.asset_id)
    room_id, asset_id = _validate_related_objects(
        database, organization_id, room_id, asset_id
    )
    if membership.role in MANAGEMENT_ROLES and room_id != request.room_id:
        if not scope_for(database, membership).covers_room(database.get(Room, room_id) if room_id else None):
            raise MaintenanceForbidden
    updates["room_id"] = room_id
    updates["asset_id"] = asset_id
    reroute = (
        ("category" in updates and updates["category"] != request.category)
        or room_id != request.room_id
    )
    for key, value in updates.items():
        setattr(request, key, value)
    if reroute:
        # v2 stage 4: a new category or place may belong to another team.
        route_request(database, request, user.id)
    _commit(database)
    database.refresh(request)
    return request


def assign_request(
    database: Session,
    organization_id: int,
    request_id: int,
    manager: User,
    staff_membership_id: int,
) -> MaintenanceRequest:
    manager_membership = _active_membership(database, manager, organization_id)
    if manager_membership.role not in MANAGEMENT_ROLES:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, manager_membership)
    if request.status not in {RequestStatus.OPEN, RequestStatus.ASSIGNED}:
        raise MaintenanceConflict
    staff = database.scalar(
        select(OrganizationMembership)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.id == staff_membership_id,
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == MembershipRole.STAFF,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            User.is_active.is_(True),
        )
    )
    if staff is None:
        raise MaintenanceNotFound
    if not covers_request(database, scope_for(database, staff), request):
        # v2 stage 3: staff only get jobs inside their working area.
        raise MaintenanceConflict
    current = _current_assignment(database, request, lock=True)
    reassigned = current is not None
    status_changed = request.status == RequestStatus.OPEN
    if current is not None:
        if current.assigned_staff_membership_id == staff.id:
            raise MaintenanceConflict
        current.ended_at = datetime.now(UTC)
        current.status = AssignmentStatus.ENDED
    assignment = MaintenanceAssignment(
        organization_id=organization_id,
        maintenance_request_id=request.id,
        assigned_staff_membership_id=staff.id,
        assigned_by_user_id=manager.id,
        status=AssignmentStatus.ACTIVE,
    )
    database.add(assignment)
    if request.status == RequestStatus.OPEN:
        _record_transition(database, request, manager, RequestStatus.ASSIGNED)
    database.flush()
    notify_maintenance_assignment(
        database,
        request,
        assignment.id,
        staff.user_id,
        manager.id,
        reassigned=reassigned,
    )
    if status_changed:
        transition_id = database.scalar(
            select(MaintenanceRequestStatusHistory.id)
            .where(
                MaintenanceRequestStatusHistory.maintenance_request_id == request.id
            )
            .order_by(MaintenanceRequestStatusHistory.id.desc())
            .limit(1)
        )
        if transition_id is not None:
            notify_maintenance_status(
                database, request, transition_id, manager.id
            )
    _commit(database)
    database.refresh(request)
    return request


def unassign_request(
    database: Session,
    organization_id: int,
    request_id: int,
    manager: User,
) -> MaintenanceRequest:
    membership = _active_membership(database, manager, organization_id)
    if membership.role not in MANAGEMENT_ROLES:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, membership)
    if request.status != RequestStatus.ASSIGNED:
        raise MaintenanceConflict
    assignment = _current_assignment(database, request, lock=True)
    if assignment is None:
        raise MaintenanceConflict
    assignment.status = AssignmentStatus.ENDED
    assignment.ended_at = datetime.now(UTC)
    _record_transition(database, request, manager, RequestStatus.OPEN)
    _commit(database)
    database.refresh(request)
    return request


def _authorized_current_staff(
    database: Session,
    request: MaintenanceRequest,
    user: User,
    membership: OrganizationMembership,
) -> MaintenanceAssignment:
    assignment = _current_assignment(database, request, lock=True)
    if (
        membership.role != MembershipRole.STAFF
        or assignment is None
        or assignment.assigned_staff_membership_id != membership.id
    ):
        raise MaintenanceForbidden
    return assignment


def transition_request(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    target: RequestStatus,
    note: str | None = None,
) -> MaintenanceRequest:
    membership = _active_membership(database, user, organization_id)
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, membership)
    assignment = None
    if target in {
        RequestStatus.IN_PROGRESS,
        RequestStatus.ON_HOLD,
        RequestStatus.COMPLETED,
    }:
        assignment = _authorized_current_staff(database, request, user, membership)
    elif target == RequestStatus.CANCELLED:
        is_owner = (
            membership.role == MembershipRole.RESIDENT
            and request.created_by == user.id
            and request.status in {RequestStatus.OPEN, RequestStatus.ASSIGNED}
        )
        is_manager = membership.role in MANAGEMENT_ROLES
        is_assigned_staff = membership.role == MembershipRole.STAFF and _is_assigned_staff(
            database, request, membership
        )
        if not (is_owner or is_manager or is_assigned_staff):
            raise MaintenanceForbidden
        assignment = _current_assignment(database, request, lock=True)
    else:
        raise MaintenanceConflict
    if target == RequestStatus.ON_HOLD and note is None:
        raise MaintenanceConflict
    _record_transition(database, request, user, target, note)
    if assignment is not None and target == RequestStatus.IN_PROGRESS:
        if request.status == RequestStatus.IN_PROGRESS and assignment.accepted_at is None:
            assignment.accepted_at = datetime.now(UTC)
            assignment.status = AssignmentStatus.ACCEPTED
    elif assignment is not None and target == RequestStatus.COMPLETED:
        assignment.status = AssignmentStatus.COMPLETED
        assignment.ended_at = datetime.now(UTC)
    elif assignment is not None and target == RequestStatus.CANCELLED:
        assignment.status = AssignmentStatus.ENDED
        assignment.ended_at = datetime.now(UTC)
    if note is not None:
        database.add(
            WorkNote(
                organization_id=organization_id,
                maintenance_request_id=request.id,
                author_user_id=user.id,
                note=note,
            )
        )
    database.flush()
    transition_id = database.scalar(
        select(MaintenanceRequestStatusHistory.id)
        .where(
            MaintenanceRequestStatusHistory.maintenance_request_id == request.id
        )
        .order_by(MaintenanceRequestStatusHistory.id.desc())
        .limit(1)
    )
    if transition_id is not None:
        notify_maintenance_status(database, request, transition_id, user.id)
    _commit(database)
    database.refresh(request)
    return request


def add_work_note(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    note: str,
) -> WorkNote:
    membership = _active_membership(database, user, organization_id)
    request = _get_request(database, organization_id, request_id)
    _assert_visible(database, request, user, membership)
    if request.status in {RequestStatus.COMPLETED, RequestStatus.CANCELLED}:
        raise MaintenanceConflict
    work_note = WorkNote(
        organization_id=organization_id,
        maintenance_request_id=request.id,
        author_user_id=user.id,
        note=note,
    )
    database.add(work_note)
    _commit(database)
    database.refresh(work_note)
    return work_note


def request_response(
    database: Session,
    request: MaintenanceRequest,
    viewer: User | None = None,
) -> MaintenanceRequestView:
    viewer_membership = (
        _active_membership(database, viewer, request.organization_id)
        if viewer is not None
        else None
    )
    viewer_role = viewer_membership.role if viewer_membership is not None else None
    staff_user = aliased(User)
    assigning_user = aliased(User)
    assignment_rows = database.execute(
        select(
            MaintenanceAssignment,
            OrganizationMembership,
            staff_user,
            assigning_user,
        )
        .join(
            OrganizationMembership,
            OrganizationMembership.id
            == MaintenanceAssignment.assigned_staff_membership_id,
        )
        .join(staff_user, staff_user.id == OrganizationMembership.user_id)
        .outerjoin(assigning_user, assigning_user.id == MaintenanceAssignment.assigned_by_user_id)
        .where(
            MaintenanceAssignment.organization_id == request.organization_id,
            MaintenanceAssignment.maintenance_request_id == request.id,
        )
        .order_by(MaintenanceAssignment.assigned_at.asc(), MaintenanceAssignment.id.asc())
    ).all()
    current_assignment = None
    assignment_history = []
    for assignment, membership, assigned_user, assigning_manager in assignment_rows:
        if (
            viewer_role == MembershipRole.STAFF
            and (viewer is None or membership.user_id != viewer.id)
        ):
            continue
        assigned_name = (
            assigned_user.full_name
            if viewer_role in MANAGEMENT_ROLES
            else "You"
            if viewer_role == MembershipRole.STAFF and viewer is not None
            and membership.user_id == viewer.id
            else "Maintenance team"
        )
        staff_membership_id = (
            membership.id
            if viewer_role in MANAGEMENT_ROLES
            or viewer_role == MembershipRole.STAFF
            and viewer is not None
            and membership.user_id == viewer.id
            else None
        )
        assigned_by_id = (
            assignment.assigned_by_user_id
            if viewer_role in MANAGEMENT_ROLES
            else None
        )
        assigned_by_name = (
            "Harbour routing"
            if assigning_manager is None
            else assigning_manager.full_name
            if viewer_role in MANAGEMENT_ROLES
            else "Organization manager"
            if viewer_role == MembershipRole.STAFF
            else "Maintenance team"
        )
        if assignment.ended_at is None:
            current_assignment = MaintenanceAssignmentView(
                id=assignment.id,
                staff_membership_id=staff_membership_id,
                staff_name=assigned_name,
                assigned_at=assignment.assigned_at,
                accepted_at=assignment.accepted_at,
            )
        assignment_history.append(
            MaintenanceAssignmentHistoryView(
                id=assignment.id,
                staff_membership_id=staff_membership_id,
                staff_name=assigned_name,
                assigned_at=assignment.assigned_at,
                accepted_at=assignment.accepted_at,
                assigned_by_user_id=assigned_by_id,
                assigned_by_name=assigned_by_name,
                ended_at=assignment.ended_at,
                status=assignment.status,
            )
        )
    note_rows = database.execute(
        select(WorkNote, User)
        .join(User, User.id == WorkNote.author_user_id)
        .where(
            WorkNote.organization_id == request.organization_id,
            WorkNote.maintenance_request_id == request.id,
        )
        .order_by(WorkNote.created_at.asc(), WorkNote.id.asc())
    ).all()
    history_rows = database.execute(
        select(MaintenanceRequestStatusHistory, User)
        .outerjoin(User, User.id == MaintenanceRequestStatusHistory.actor_user_id)
        .where(
            MaintenanceRequestStatusHistory.organization_id == request.organization_id,
            MaintenanceRequestStatusHistory.maintenance_request_id == request.id,
        )
        .order_by(
            MaintenanceRequestStatusHistory.created_at.asc(),
            MaintenanceRequestStatusHistory.id.asc(),
        )
    ).all()
    issue_rows = database.execute(
        select(MaintenanceIssue, User)
        .outerjoin(User, User.id == MaintenanceIssue.resolved_by_user_id)
        .where(
            MaintenanceIssue.organization_id == request.organization_id,
            MaintenanceIssue.maintenance_request_id == request.id,
        )
        .order_by(MaintenanceIssue.id.asc())
    ).all()
    issues_view = [
        MaintenanceIssueView(
            id=iss.id,
            maintenance_request_id=iss.maintenance_request_id,
            title=iss.title,
            description=iss.description,
            category=iss.category,
            priority=iss.priority,
            status=iss.status,
            resolved_at=iss.resolved_at,
            resolved_by_user_id=iss.resolved_by_user_id if viewer_role in MANAGEMENT_ROLES else None,
            resolved_by_name=(
                res_user.full_name
                if res_user and viewer_role in MANAGEMENT_ROLES
                else "Staff member" if res_user
                else None
            ),
            resolution_notes=iss.resolution_notes,
            created_at=iss.created_at,
            updated_at=iss.updated_at,
        )
        for iss, res_user in issue_rows
    ]
    total_issues = len(issues_view)
    resolved_issues = sum(1 for i in issues_view if i.status == RequestStatus.COMPLETED)

    return MaintenanceRequestView(
        id=request.id,
        organization_id=request.organization_id,
        created_by=request.created_by,
        source=request.source,
        reporter_name=request.reporter_name,
        reporter_contact=request.reporter_contact,
        room_id=request.room_id,
        asset_id=request.asset_id,
        title=request.title,
        description=request.description,
        category=request.category,
        priority=request.priority,
        status=request.status,
        completed_at=request.completed_at,
        created_at=request.created_at,
        updated_at=request.updated_at,
        team_id=request.team_id,
        team_name=team_names(database, {request.team_id}).get(request.team_id) if request.team_id else None,
        **_place_fields(_place_names(database, [request]), request),
        current_assignment=current_assignment,
        issue_count=total_issues,
        resolved_issue_count=resolved_issues,
        issues=issues_view,
        assignment_history=assignment_history,
        work_notes=[
            WorkNoteView(
                id=note.id,
                author_user_id=(
                    note.author_user_id
                    if viewer_role in MANAGEMENT_ROLES
                    else None
                ),
                author_name=(
                    author.full_name
                    if viewer_role in MANAGEMENT_ROLES
                    else "You"
                    if viewer is not None and note.author_user_id == viewer.id
                    else "Maintenance team"
                ),
                note=note.note,
                created_at=note.created_at,
            )
            for note, author in note_rows
        ],
        status_history=[
            StatusHistoryView(
                id=history.id,
                previous_status=history.previous_status,
                new_status=history.new_status,
                actor_user_id=(
                    history.actor_user_id
                    if viewer_role in MANAGEMENT_ROLES
                    else None
                ),
                actor_name=(
                    (
                        actor.full_name
                        if actor is not None
                        else f"{request.reporter_name or 'Public reporter'} (via QR)"
                    )
                    if viewer_role in MANAGEMENT_ROLES
                    else "You"
                    if viewer is not None and history.actor_user_id == viewer.id
                    else "Maintenance team"
                ),
                note=history.note,
                created_at=history.created_at,
            )
            for history, actor in history_rows
        ],
    )


def request_summary_responses(
    database: Session,
    requests: list[MaintenanceRequest],
    viewer: User,
) -> list[MaintenanceRequestSummaryView]:
    if not requests:
        return []
    membership = _active_membership(
        database, viewer, requests[0].organization_id
    )
    assignments: dict[int, MaintenanceAssignmentView] = {}
    request_ids = [request.id for request in requests]
    rows = database.execute(
        select(MaintenanceAssignment, OrganizationMembership, User)
        .join(
            OrganizationMembership,
            OrganizationMembership.id
            == MaintenanceAssignment.assigned_staff_membership_id,
        )
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            MaintenanceAssignment.organization_id == requests[0].organization_id,
            MaintenanceAssignment.maintenance_request_id.in_(request_ids),
            MaintenanceAssignment.ended_at.is_(None),
        )
    ).all()
    for assignment, staff_membership, staff_user in rows:
        if (
            membership.role == MembershipRole.STAFF
            and staff_membership.user_id != viewer.id
        ):
            continue
        assignments[assignment.maintenance_request_id] = MaintenanceAssignmentView(
            id=assignment.id,
            staff_membership_id=(
                staff_membership.id
                if membership.role in MANAGEMENT_ROLES
                or membership.role == MembershipRole.STAFF
                else None
            ),
            staff_name=(
                staff_user.full_name
                if membership.role in MANAGEMENT_ROLES
                else "You"
                if membership.role == MembershipRole.STAFF
                else "Maintenance team"
            ),
            assigned_at=assignment.assigned_at,
            accepted_at=assignment.accepted_at,
        )

    issue_counts: dict[int, int] = {}
    resolved_counts: dict[int, int] = {}
    if request_ids:
        for req_id, tot in database.execute(
            select(
                MaintenanceIssue.maintenance_request_id,
                func.count(MaintenanceIssue.id),
            )
            .where(
                MaintenanceIssue.organization_id == requests[0].organization_id,
                MaintenanceIssue.maintenance_request_id.in_(request_ids),
            )
            .group_by(MaintenanceIssue.maintenance_request_id)
        ).all():
            issue_counts[req_id] = tot

        for req_id, res in database.execute(
            select(
                MaintenanceIssue.maintenance_request_id,
                func.count(MaintenanceIssue.id),
            )
            .where(
                MaintenanceIssue.organization_id == requests[0].organization_id,
                MaintenanceIssue.maintenance_request_id.in_(request_ids),
                MaintenanceIssue.status == RequestStatus.COMPLETED,
            )
            .group_by(MaintenanceIssue.maintenance_request_id)
        ).all():
            resolved_counts[req_id] = res

    names = team_names(database, {r.team_id for r in requests if r.team_id})
    places = _place_names(database, requests)
    return [
        MaintenanceRequestSummaryView(
            id=request.id,
            organization_id=request.organization_id,
            created_by=request.created_by,
            source=request.source,
            reporter_name=request.reporter_name,
            reporter_contact=request.reporter_contact,
            room_id=request.room_id,
            asset_id=request.asset_id,
            title=request.title,
            description=request.description,
            category=request.category,
            priority=request.priority,
            status=request.status,
            completed_at=request.completed_at,
            created_at=request.created_at,
            updated_at=request.updated_at,
            team_id=request.team_id,
            team_name=names.get(request.team_id) if request.team_id else None,
            **_place_fields(places, request),
            current_assignment=assignments.get(request.id),
            issue_count=issue_counts.get(request.id, 0),
            resolved_issue_count=resolved_counts.get(request.id, 0),
        )
        for request in requests
    ]


def resolve_issue(
    database: Session,
    organization_id: int,
    request_id: int,
    issue_id: int,
    user: User,
    resolution_notes: str | None = None,
) -> MaintenanceIssue:
    membership = _active_membership(database, user, organization_id)
    if membership.role not in {MembershipRole.STAFF, *MANAGEMENT_ROLES}:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, membership)
    if membership.role == MembershipRole.STAFF and not _is_assigned_staff(database, request, membership):
        raise MaintenanceForbidden
    issue = database.scalar(
        select(MaintenanceIssue).where(
            MaintenanceIssue.id == issue_id,
            MaintenanceIssue.maintenance_request_id == request_id,
            MaintenanceIssue.organization_id == organization_id,
        ).with_for_update()
    )
    if issue is None:
        raise MaintenanceNotFound
    if issue.status == RequestStatus.COMPLETED:
        raise MaintenanceConflict

    issue.status = RequestStatus.COMPLETED
    issue.resolved_at = datetime.now(UTC)
    issue.resolved_by_user_id = user.id
    issue.resolution_notes = resolution_notes

    database.add(
        WorkNote(
            organization_id=organization_id,
            maintenance_request_id=request_id,
            author_user_id=user.id,
            note=f"Issue '{issue.title}' resolved: {resolution_notes or 'Fixed'}",
        )
    )

    # Check if all issues for this request are now resolved
    unresolved = database.scalar(
        select(func.count(MaintenanceIssue.id)).where(
            MaintenanceIssue.maintenance_request_id == request_id,
            MaintenanceIssue.organization_id == organization_id,
            MaintenanceIssue.status.notin_([RequestStatus.COMPLETED, RequestStatus.CANCELLED]),
        )
    ) or 0

    if unresolved == 0 and request.status in {RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS}:
        _record_transition(database, request, user, RequestStatus.COMPLETED, "All sub-issues resolved")
        assignment = _current_assignment(database, request, lock=True)
        if assignment is not None:
            assignment.status = AssignmentStatus.COMPLETED
            assignment.ended_at = datetime.now(UTC)

    _commit(database)
    database.refresh(issue)
    return issue


def reopen_issue(
    database: Session,
    organization_id: int,
    request_id: int,
    issue_id: int,
    user: User,
    notes: str | None = None,
) -> MaintenanceIssue:
    membership = _active_membership(database, user, organization_id)
    if membership.role not in {MembershipRole.STAFF, *MANAGEMENT_ROLES}:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, membership)
    if membership.role == MembershipRole.STAFF and not _is_assigned_staff(database, request, membership):
        raise MaintenanceForbidden
    issue = database.scalar(
        select(MaintenanceIssue).where(
            MaintenanceIssue.id == issue_id,
            MaintenanceIssue.maintenance_request_id == request_id,
            MaintenanceIssue.organization_id == organization_id,
        ).with_for_update()
    )
    if issue is None:
        raise MaintenanceNotFound
    if issue.status != RequestStatus.COMPLETED:
        raise MaintenanceConflict

    issue.status = RequestStatus.IN_PROGRESS
    issue.resolved_at = None
    issue.resolved_by_user_id = None
    issue.resolution_notes = None

    database.add(
        WorkNote(
            organization_id=organization_id,
            maintenance_request_id=request_id,
            author_user_id=user.id,
            note=f"Issue '{issue.title}' reopened: {notes or 'Requires further attention'}",
        )
    )

    if request.status == RequestStatus.COMPLETED:
        request.status = RequestStatus.IN_PROGRESS
        request.completed_at = None
        database.add(
            MaintenanceRequestStatusHistory(
                organization_id=organization_id,
                maintenance_request_id=request_id,
                previous_status=RequestStatus.COMPLETED,
                new_status=RequestStatus.IN_PROGRESS,
                actor_user_id=user.id,
                note="Reopened due to unresolved sub-issue",
            )
        )

    _commit(database)
    database.refresh(issue)
    return issue


def get_room_on_call(
    database: Session,
    organization_id: int,
    room_id: int,
    user: User,
) -> RoomOnCallView:
    membership = _active_membership(database, user, organization_id)
    room = database.scalar(
        select(Room).where(
            Room.id == room_id,
            Room.organization_id == organization_id,
        )
    )
    if room is None:
        raise MaintenanceNotFound
    if membership.role in MANAGEMENT_ROLES and not scope_for(database, membership).covers_room(room):
        raise MaintenanceNotFound

    b_name = None
    blk_name = None
    flr_label = None
    flr_num = None

    if room.building_id:
        b = database.get(Building, room.building_id)
        if b:
            b_name = b.name
    if room.block_id:
        blk = database.get(Block, room.block_id)
        if blk:
            blk_name = blk.name
    if room.floor_id:
        flr = database.get(Floor, room.floor_id)
        if flr:
            flr_label = flr.floor_label
            flr_num = flr.floor_number

    path_parts = []
    if b_name:
        path_parts.append(b_name)
    if blk_name:
        path_parts.append(blk_name)
    if flr_label:
        path_parts.append(flr_label)
    elif flr_num is not None:
        path_parts.append(f"Floor {flr_num}")
    path_parts.append(room.name)
    hierarchy_path = " → ".join(path_parts)

    hierarchy_info = RoomHierarchyInfo(
        building_id=room.building_id,
        building_name=b_name,
        block_id=room.block_id,
        block_name=blk_name,
        floor_id=room.floor_id,
        floor_number=flr_num,
        floor_label=flr_label,
        path=hierarchy_path,
    )

    complaints = database.scalars(
        select(MaintenanceRequest)
        .where(
            MaintenanceRequest.organization_id == organization_id,
            MaintenanceRequest.room_id == room_id,
        )
        .order_by(MaintenanceRequest.created_at.desc())
    ).all()

    visible_complaints = []
    for req in complaints:
        try:
            _assert_visible(database, req, user, membership)
            visible_complaints.append(req)
        except MaintenanceNotFound:
            continue

    open_complaints = [
        request_response(database, req, user)
        for req in visible_complaints
        if req.status in {RequestStatus.OPEN, RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD}
    ]

    complaint_history = [
        request_response(database, req, user)
        for req in visible_complaints
        if req.status in {RequestStatus.COMPLETED, RequestStatus.CANCELLED}
    ]

    staff_rows = database.execute(
        select(User.full_name)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .join(MaintenanceAssignment, MaintenanceAssignment.assigned_staff_membership_id == OrganizationMembership.id)
        .join(MaintenanceRequest, MaintenanceRequest.id == MaintenanceAssignment.maintenance_request_id)
        .where(
            MaintenanceRequest.room_id == room_id,
            MaintenanceRequest.status.in_({RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD}),
            MaintenanceAssignment.ended_at.is_(None),
        )
    ).all()
    assigned_staff = sorted(list({row[0] for row in staff_rows}))

    return RoomOnCallView(
        room_id=room.id,
        organization_id=room.organization_id,
        name=room.name,
        room_type=room.room_type.value if hasattr(room.room_type, "value") else str(room.room_type),
        description=room.description,
        capacity=room.capacity,
        is_active=room.is_active,
        is_bookable=room.is_bookable,
        amenities=room.amenities or [],
        hierarchy=hierarchy_info,
        open_complaints=open_complaints,
        complaint_history=complaint_history,
        assigned_staff_names=assigned_staff,
    )


# ---------------------------------------------------------------- v2 stage 4
def claim_request(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
) -> MaintenanceRequest:
    """A staff member takes an unassigned job from one of their team queues."""
    membership = _active_membership(database, user, organization_id)
    if membership.role != MembershipRole.STAFF:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    in_my_queue = (
        request.team_id is not None
        and request.team_id in team_ids_of(database, membership)
        and covers_request(database, scope_for(database, membership), request)
    )
    if not in_my_queue:
        raise MaintenanceNotFound
    if request.status != RequestStatus.OPEN or _current_assignment(database, request) is not None:
        raise MaintenanceConflict
    assignment = MaintenanceAssignment(
        organization_id=organization_id,
        maintenance_request_id=request.id,
        assigned_staff_membership_id=membership.id,
        assigned_by_user_id=user.id,
        status=AssignmentStatus.ACTIVE,
    )
    database.add(assignment)
    _record_transition(database, request, user, RequestStatus.ASSIGNED, "Claimed from the team queue")
    _commit(database)
    database.refresh(request)
    return request


def change_request_team(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    team_id: int | None,
) -> MaintenanceRequest:
    """Manager override: move a request to another team or to the manager queue."""
    from app.services.teams import set_request_team

    membership = _active_membership(database, user, organization_id)
    if membership.role not in MANAGEMENT_ROLES:
        raise MaintenanceForbidden
    request = _get_request(database, organization_id, request_id, lock=True)
    _assert_in_scope(database, request, membership)
    if request.status in {RequestStatus.COMPLETED, RequestStatus.CANCELLED}:
        raise MaintenanceConflict
    organization = database.get(Organization, organization_id)
    set_request_team(database, organization, user, request, team_id)
    _commit(database)
    database.refresh(request)
    return request


def _place_names(database: Session, requests) -> tuple[dict[int, str], dict[int, str]]:
    """Room and asset names for a batch of requests (one query each)."""
    from app.db.models import Asset, Room

    room_ids = {r.room_id for r in requests if r.room_id is not None}
    asset_ids = {r.asset_id for r in requests if r.asset_id is not None}
    rooms = dict(database.execute(select(Room.id, Room.name).where(Room.id.in_(room_ids))).all()) if room_ids else {}
    assets = dict(database.execute(select(Asset.id, Asset.name).where(Asset.id.in_(asset_ids))).all()) if asset_ids else {}
    return rooms, assets


def _place_fields(places: tuple[dict[int, str], dict[int, str]], request) -> dict[str, str | None]:
    rooms, assets = places
    return {
        "room_name": rooms.get(request.room_id) if request.room_id is not None else None,
        "asset_name": assets.get(request.asset_id) if request.asset_id is not None else None,
    }
