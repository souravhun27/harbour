from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.enums import InvitationStatus, MembershipRole, MembershipStatus
from app.db.models import OrganizationInvitation, OrganizationMembership, User
from app.db.session import get_db
from app.services.positions import position_fields
from app.schemas.invitations import (
    InvitationAcceptance,
    InvitationAcceptNewUserRequest,
    InvitationCreated,
    InvitationCreateRequest,
    InvitationPage,
    InvitationPreview,
    InvitationSummary,
    InvitationTokenRequest,
    MemberDirectoryItem,
    MemberDirectoryPage,
)
from app.services import invitations as service


organization_router = APIRouter()
public_router = APIRouter()

_UNAVAILABLE_MESSAGES = {
    InvitationStatus.EXPIRED: "This invitation has expired. Ask a manager for a new one.",
    InvitationStatus.REVOKED: "This invitation was revoked. Ask a manager for a new one.",
    InvitationStatus.ACCEPTED: "This invitation has already been used.",
}


def _area_label(database: Session, membership: OrganizationMembership) -> str | None:
    from app.core.scopes import SCOPED_ROLES, describe, scope_for

    if membership.role not in SCOPED_ROLES:
        return None
    return describe(database, membership.organization_id, scope_for(database, membership))


def room_label(database: Session, room_id: int | None) -> str | None:
    """'A-101 · Tower A' style label for a flat or room."""
    if room_id is None:
        return None
    from app.db.models import Building, Room

    room = database.get(Room, room_id)
    if room is None:
        return None
    building = database.get(Building, room.building_id) if room.building_id else None
    return f"{room.name} · {building.name}" if building else room.name


def _invitation_extras(database: Session, invitation: OrganizationInvitation) -> dict:
    from app.core.scopes import describe
    from app.db.models import Team
    from app.services.scopes import scope_from_dict

    scope = scope_from_dict(invitation.area)
    team = database.get(Team, invitation.team_id) if invitation.team_id else None
    return {
        "full_name": invitation.full_name,
        "area_label": describe(database, invitation.organization_id, scope) if scope else None,
        "team_name": team.name if team else None,
        "room_label": room_label(database, invitation.room_id),
    }


def _summary(invitation: OrganizationInvitation, database: Session | None = None) -> InvitationSummary:
    extras = _invitation_extras(database, invitation) if database is not None else {}
    return InvitationSummary(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        status=service.effective_status(invitation),
        invited_by_name=invitation.invited_by.full_name,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        revoked_at=invitation.revoked_at,
        created_at=invitation.created_at,
        **position_fields(invitation.organization, invitation.role, invitation.position_key),
        **extras,
    )


_DELIVERY_NOTICES = {
    "SENT": "We emailed this link to them. You can also copy it and share it yourself.",
    "FAILED": "The email couldn't be sent. Copy the link and share it yourself.",
    "NOT_CONFIGURED": "Email isn't set up on this server, so nothing was emailed. Copy the link and share it yourself (WhatsApp, SMS…).",
}


def _created(invitation: OrganizationInvitation, token: str, database: Session | None = None) -> InvitationCreated:
    delivery = getattr(invitation, "email_delivery", "NOT_CONFIGURED")
    reason = ""
    if delivery.startswith("FAILED"):
        delivery, _, reason = delivery.partition(":")
    notice = _DELIVERY_NOTICES.get(delivery, _DELIVERY_NOTICES["NOT_CONFIGURED"])
    if reason:
        notice = f"{notice} Reason: {reason}"
    return InvitationCreated(
        email_delivery=delivery,
        notice=notice,
        invitation=_summary(invitation, database),
        invite_path=service.invite_path(token),
        invite_url=service.invite_url(token),
    )


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, service.InvitationNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "Invitation or organization not found")
    if isinstance(exc, service.InvitationForbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "Insufficient permissions")
    if isinstance(exc, service.InvitationConflict):
        return HTTPException(status.HTTP_409_CONFLICT, exc.message)
    if isinstance(exc, service.InvitationInvalid):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.message)
    if isinstance(exc, service.InvitationUnavailable):
        return HTTPException(
            status.HTTP_410_GONE,
            _UNAVAILABLE_MESSAGES.get(exc.status, "This invitation is no longer valid."),
        )
    raise exc


_SERVICE_ERRORS = (
    service.InvitationNotFound,
    service.InvitationForbidden,
    service.InvitationConflict,
    service.InvitationUnavailable,
    service.InvitationInvalid,
)


@organization_router.post(
    "/{organization_id}/invitations",
    response_model=InvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    organization_id: int,
    request: InvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> InvitationCreated:
    try:
        invitation, token = service.create_invitation(
            database, organization_id, current_user, request.email, request.role,
            position_key=request.position_key,
            full_name=request.full_name,
            area=request.area.model_dump() if request.area is not None else None,
            team_id=request.team_id,
            room_id=request.room_id,
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return _created(invitation, token, database)


@organization_router.get(
    "/{organization_id}/invitations", response_model=InvitationPage
)
def list_invitations(
    organization_id: int,
    status_filter: InvitationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1, le=10_000),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> InvitationPage:
    try:
        rows, total = service.list_invitations(
            database,
            organization_id,
            current_user,
            status=status_filter,
            search=search,
            page=page,
            page_size=page_size,
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return InvitationPage(
        items=[_summary(row, database) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@organization_router.post(
    "/{organization_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationSummary,
)
def revoke_invitation(
    organization_id: int,
    invitation_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> InvitationSummary:
    try:
        invitation = service.revoke_invitation(
            database, organization_id, current_user, invitation_id
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return _summary(invitation, database)


@organization_router.post(
    "/{organization_id}/invitations/{invitation_id}/resend",
    response_model=InvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def resend_invitation(
    organization_id: int,
    invitation_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> InvitationCreated:
    try:
        invitation, token = service.resend_invitation(
            database, organization_id, current_user, invitation_id
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return _created(invitation, token, database)


@organization_router.get(
    "/{organization_id}/members/directory", response_model=MemberDirectoryPage
)
def member_directory(
    organization_id: int,
    search: str | None = Query(default=None, max_length=120),
    role: MembershipRole | None = None,
    status_filter: MembershipStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1, le=10_000),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MemberDirectoryPage:
    try:
        rows, total = service.list_member_directory(
            database,
            organization_id,
            current_user,
            search=search,
            role=role,
            status=status_filter,
            page=page,
            page_size=page_size,
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return MemberDirectoryPage(
        items=[
            MemberDirectoryItem(
                id=row.id,
                user_id=row.user_id,
                full_name=row.user.full_name,
                email=row.user.email,
                user_is_active=row.user.is_active,
                role=row.role,
                status=row.status,
                created_at=row.created_at,
                updated_at=row.updated_at,
                **position_fields(row.organization, row.role, row.position_key),
                area_label=_area_label(database, row),
                home_room_id=row.home_room_id,
                home_label=room_label(database, row.home_room_id),
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def _acceptance(
    invitation: OrganizationInvitation, membership: OrganizationMembership
) -> InvitationAcceptance:
    return InvitationAcceptance(
        organization_id=invitation.organization_id,
        organization_name=invitation.organization.name,
        role=membership.role,
        status=membership.status,
        email=invitation.email,
    )


@public_router.post("/validate", response_model=InvitationPreview)
def validate_invitation(
    request: InvitationTokenRequest,
    database: Session = Depends(get_db),
) -> InvitationPreview:
    try:
        invitation, state, account_exists = service.preview_invitation(
            database, request.token
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    if state != InvitationStatus.PENDING:
        return InvitationPreview(status=state)
    return InvitationPreview(
        status=state,
        organization_name=invitation.organization.name,
        role=invitation.role,
        email=invitation.email,
        expires_at=invitation.expires_at,
        account_exists=account_exists,
    )


@public_router.post(
    "/accept-new",
    response_model=InvitationAcceptance,
    status_code=status.HTTP_201_CREATED,
)
def accept_new_user(
    request: InvitationAcceptNewUserRequest,
    database: Session = Depends(get_db),
) -> InvitationAcceptance:
    try:
        invitation, membership = service.accept_as_new_user(
            database, request.token, request.full_name, request.password
        )
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return _acceptance(invitation, membership)


@public_router.post("/accept", response_model=InvitationAcceptance)
def accept_existing_user(
    request: InvitationTokenRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> InvitationAcceptance:
    try:
        invitation, membership = service.accept_as_existing_user(
            database, request.token, current_user
        )
    except service.InvitationForbidden:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This invitation was sent to a different email address.",
        ) from None
    except _SERVICE_ERRORS as exc:
        raise _translate(exc) from None
    return _acceptance(invitation, membership)
