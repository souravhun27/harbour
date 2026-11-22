from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.enums import Priority, RequestStatus
from app.db.models import User
from app.db.session import get_db
from pydantic import BaseModel, ConfigDict

from app.schemas.maintenance import (
    AssignmentCreate,
    HoldRequest,
    MaintenanceIssueResolveRequest,
    MaintenanceIssueView,
    MaintenanceRequestCreate,
    MaintenanceRequestList,
    MaintenanceRequestPatch,
    MaintenanceRequestView,
    RoomOnCallView,
    StatusHistoryView,
    TransitionRequest,
    WorkNoteCreate,
    WorkNoteView,
)
from app.services.maintenance import (
    MaintenanceConflict,
    MaintenanceForbidden,
    MaintenanceNotFound,
    add_work_note,
    assign_request,
    change_request_team,
    claim_request,
    create_request,
    get_request,
    get_room_on_call,
    list_requests,
    reopen_issue,
    request_response,
    request_summary_responses,
    resolve_issue,
    transition_request,
    unassign_request,
    update_request,
)


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, MaintenanceNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Maintenance request or organization not found",
        ) from None
    if isinstance(error, MaintenanceForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, MaintenanceConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The maintenance operation conflicts with the current state",
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (MaintenanceNotFound, MaintenanceForbidden, MaintenanceConflict) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


@router.post(
    "/{organization_id}/maintenance-requests",
    response_model=MaintenanceRequestView,
    status_code=status.HTTP_201_CREATED,
)
def create_maintenance_request(
    organization_id: int,
    payload: MaintenanceRequestCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    request = _call(create_request, database, organization_id, current_user, payload)
    return request_response(database, request, current_user)


@router.get(
    "/{organization_id}/maintenance-requests",
    response_model=MaintenanceRequestList,
)
def list_maintenance_requests(
    organization_id: int,
    request_status: RequestStatus | None = Query(default=None, alias="status"),
    status_group: Literal["active", "completed", "cancelled"] | None = None,
    assignment_scope: Literal["active", "history", "team"] | None = None,
    team_id: int | None = Query(default=None, gt=0),
    unrouted: bool = False,
    priority: Priority | None = None,
    category: str | None = Query(default=None, min_length=1, max_length=80),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    room_id: int | None = Query(default=None, gt=0),
    asset_id: int | None = Query(default=None, gt=0),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    completed_from: datetime | None = None,
    completed_to: datetime | None = None,
    assigned_staff_id: int | None = Query(default=None, gt=0),
    sort: str = Query(
        default="created_desc",
        pattern="^(created_asc|created_desc|updated_desc)$",
    ),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestList:
    if any(
        value is not None
        and (value.tzinfo is None or value.utcoffset() is None)
        for value in (created_from, created_to, completed_from, completed_to)
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Date filters must include a timezone",
        )
    if created_from is not None and created_to is not None and created_from > created_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="created_from must not be later than created_to",
        )
    if (
        completed_from is not None
        and completed_to is not None
        and completed_from > completed_to
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="completed_from must not be later than completed_to",
        )
    if search is not None and not search.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="search must contain a non-whitespace character",
        )
    if status_group is not None and request_status is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Use either status or status_group, not both",
        )
    if (
        (completed_from is not None or completed_to is not None)
        and assignment_scope != "history"
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Completion dates are only available in assignment history",
        )
    requests, total = _call(
        list_requests,
        database,
        organization_id,
        current_user,
        request_status=request_status,
        status_group=status_group,
        assignment_scope=assignment_scope,
        priority=priority,
        category=category,
        search=search.strip() if search is not None else None,
        room_id=room_id,
        asset_id=asset_id,
        created_from=created_from,
        created_to=created_to,
        completed_from=completed_from,
        completed_to=completed_to,
        assigned_staff_id=assigned_staff_id,
        sort=sort,
        limit=limit,
        offset=offset,
        team_id=team_id,
        unrouted=unrouted,
    )
    return MaintenanceRequestList(
        items=request_summary_responses(database, requests, current_user),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{organization_id}/maintenance-requests/{request_id}",
    response_model=MaintenanceRequestView,
)
def get_maintenance_request(
    organization_id: int,
    request_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    request = _call(get_request, database, organization_id, request_id, current_user)
    return request_response(database, request, current_user)


@router.patch(
    "/{organization_id}/maintenance-requests/{request_id}",
    response_model=MaintenanceRequestView,
)
def patch_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: MaintenanceRequestPatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    request = _call(
        update_request,
        database,
        organization_id,
        request_id,
        current_user,
        payload,
    )
    return request_response(database, request, current_user)


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/assignments",
    response_model=MaintenanceRequestView,
)
def assign_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: AssignmentCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    request = _call(
        assign_request,
        database,
        organization_id,
        request_id,
        current_user,
        payload.staff_membership_id,
    )
    return request_response(database, request, current_user)


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/unassign",
    response_model=MaintenanceRequestView,
)
def unassign_maintenance_request(
    organization_id: int,
    request_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    request = _call(
        unassign_request, database, organization_id, request_id, current_user
    )
    return request_response(database, request, current_user)


def _transition(
    organization_id: int,
    request_id: int,
    target: RequestStatus,
    note: str | None,
    current_user: User,
    database: Session,
) -> MaintenanceRequestView:
    request = _call(
        transition_request,
        database,
        organization_id,
        request_id,
        current_user,
        target,
        note,
    )
    return request_response(database, request, current_user)


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/start",
    response_model=MaintenanceRequestView,
)
def start_maintenance_request(
    organization_id: int,
    request_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    return _transition(
        organization_id,
        request_id,
        RequestStatus.IN_PROGRESS,
        None,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/hold",
    response_model=MaintenanceRequestView,
)
def hold_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: HoldRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    return _transition(
        organization_id,
        request_id,
        RequestStatus.ON_HOLD,
        payload.note,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/resume",
    response_model=MaintenanceRequestView,
)
def resume_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: TransitionRequest | None = None,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    return _transition(
        organization_id,
        request_id,
        RequestStatus.IN_PROGRESS,
        payload.note if payload else None,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/complete",
    response_model=MaintenanceRequestView,
)
def complete_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: TransitionRequest | None = None,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    return _transition(
        organization_id,
        request_id,
        RequestStatus.COMPLETED,
        payload.note if payload else None,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/cancel",
    response_model=MaintenanceRequestView,
)
def cancel_maintenance_request(
    organization_id: int,
    request_id: int,
    payload: TransitionRequest | None = None,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    return _transition(
        organization_id,
        request_id,
        RequestStatus.CANCELLED,
        payload.note if payload else None,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/notes",
    response_model=WorkNoteView,
    status_code=status.HTTP_201_CREATED,
)
def add_maintenance_work_note(
    organization_id: int,
    request_id: int,
    payload: WorkNoteCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> WorkNoteView:
    note = _call(
        add_work_note,
        database,
        organization_id,
        request_id,
        current_user,
        payload.note,
    )
    return WorkNoteView(
        id=note.id,
        author_user_id=note.author_user_id,
        author_name=current_user.full_name,
        note=note.note,
        created_at=note.created_at,
    )


@router.get(
    "/{organization_id}/maintenance-requests/{request_id}/timeline",
    response_model=list[StatusHistoryView],
)
def get_maintenance_timeline(
    organization_id: int,
    request_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> list[StatusHistoryView]:
    request = _call(get_request, database, organization_id, request_id, current_user)
    return request_response(database, request, current_user).status_history


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/issues/{issue_id}/resolve",
    response_model=MaintenanceIssueView,
)
def resolve_maintenance_issue(
    organization_id: int,
    request_id: int,
    issue_id: int,
    payload: MaintenanceIssueResolveRequest | None = None,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceIssueView:
    notes = payload.resolution_notes if payload else None
    issue = _call(
        resolve_issue,
        database,
        organization_id,
        request_id,
        issue_id,
        current_user,
        notes,
    )
    return MaintenanceIssueView(
        id=issue.id,
        maintenance_request_id=issue.maintenance_request_id,
        title=issue.title,
        description=issue.description,
        category=issue.category,
        priority=issue.priority,
        status=issue.status,
        resolved_at=issue.resolved_at,
        resolved_by_user_id=issue.resolved_by_user_id,
        resolved_by_name=current_user.full_name,
        resolution_notes=issue.resolution_notes,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/issues/{issue_id}/reopen",
    response_model=MaintenanceIssueView,
)
def reopen_maintenance_issue(
    organization_id: int,
    request_id: int,
    issue_id: int,
    payload: TransitionRequest | None = None,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceIssueView:
    notes = payload.note if payload else None
    issue = _call(
        reopen_issue,
        database,
        organization_id,
        request_id,
        issue_id,
        current_user,
        notes,
    )
    return MaintenanceIssueView(
        id=issue.id,
        maintenance_request_id=issue.maintenance_request_id,
        title=issue.title,
        description=issue.description,
        category=issue.category,
        priority=issue.priority,
        status=issue.status,
        resolved_at=issue.resolved_at,
        resolved_by_user_id=issue.resolved_by_user_id,
        resolved_by_name=None,
        resolution_notes=issue.resolution_notes,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


@router.get(
    "/{organization_id}/rooms/{room_id}/on-call",
    response_model=RoomOnCallView,
)
def get_room_on_call_view(
    organization_id: int,
    room_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> RoomOnCallView:
    return _call(
        get_room_on_call,
        database,
        organization_id,
        room_id,
        current_user,
    )


class TeamChange(BaseModel):
    """v2 stage 4: move a request to a team, or to the manager queue (null)."""

    model_config = ConfigDict(extra="forbid")

    team_id: int | None


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/claim",
    response_model=MaintenanceRequestView,
)
def claim_maintenance_request(
    organization_id: int,
    request_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    request = _call(claim_request, database, organization_id, request_id, current_user)
    return request_response(database, request, current_user)


@router.put(
    "/{organization_id}/maintenance-requests/{request_id}/team",
    response_model=MaintenanceRequestView,
)
def change_maintenance_request_team(
    organization_id: int,
    request_id: int,
    payload: TeamChange,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceRequestView:
    from app.services.teams import TeamInvalid, TeamNotFound

    try:
        request = _call(change_request_team, database, organization_id, request_id, current_user, payload.team_id)
    except TeamNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found") from None
    except TeamInvalid as error:
        raise HTTPException(error.status_code, error.message) from None
    return request_response(database, request, current_user)
