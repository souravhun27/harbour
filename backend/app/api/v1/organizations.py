from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import get_current_user
from app.db.enums import ADMIN_ROLES, MANAGEMENT_ROLES, MembershipRole, MembershipStatus
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import get_db
from app.schemas.organization import (
    MembershipRolePatch,
    MembershipSummary,
    OrganizationCreateRequest,
    OrganizationMembershipView,
    OrganizationPatchRequest,
    OrganizationResponse,
    OrganizationSettings,
    OrganizationSettingsPatch,
)
from app.core.positions import template_for
from app.services.positions import position_fields
from app.services.organizations import (
    OrganizationConflict,
    OrganizationForbidden,
    OrganizationNotFound,
    create_organization,
    get_accessible_organization,
    get_membership,
    organization_response_data,
    set_membership_role,
    set_membership_status,
)


router = APIRouter()
_MANAGER_ONLY = MANAGEMENT_ROLES
# Organization profile/settings, role changes and membership status are owned
# by the Organization Admin; managers run day-to-day operations only.
_ADMIN_ONLY = ADMIN_ROLES


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, OrganizationNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization or membership not found",
        ) from None
    if isinstance(error, OrganizationForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, OrganizationConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The organization operation conflicts with existing data or state",
        ) from None
    raise error


def _get_organization(
    database: Session,
    user: User,
    organization_id: int,
    *,
    manager_required: bool = False,
    admin_required: bool = False,
    for_update: bool = False,
) -> Organization:
    try:
        return get_accessible_organization(
            database,
            user,
            organization_id,
            allowed_roles=(
                _ADMIN_ONLY
                if admin_required
                else _MANAGER_ONLY if manager_required else None
            ),
            for_update=for_update,
        )
    except (OrganizationNotFound, OrganizationForbidden) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


def _organization_response(
    database: Session, organization: Organization
) -> OrganizationResponse:
    return OrganizationResponse.model_validate(
        organization_response_data(database, organization)
    )


@router.get("/me", response_model=list[OrganizationMembershipView])
def my_organizations(
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> list[OrganizationMembershipView]:
    memberships = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.organization))
        .where(OrganizationMembership.user_id == current_user.id)
        .order_by(OrganizationMembership.organization_id)
    ).all()
    return [
        OrganizationMembershipView(
            organization_id=membership.organization.id,
            organization_name=membership.organization.name,
            organization_slug=membership.organization.slug,
            organization_type=membership.organization.organization_type,
            organization_is_active=membership.organization.is_active,
            membership_id=membership.id,
            role=membership.role,
            status=membership.status,
            **position_fields(membership.organization, membership.role, membership.position_key),
            member_label=template_for(membership.organization).member_label,
            home_room_id=membership.home_room_id,
            home_label=_home_label(database, membership.home_room_id),
        )
        for membership in memberships
    ]


def _home_label(database: Session, room_id: int | None) -> str | None:
    from app.db.models import Room
    from app.services.joining import room_label

    return room_label(database, database.get(Room, room_id)) if room_id else None


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_organization_route(
    request: OrganizationCreateRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationResponse:
    try:
        organization = create_organization(database, current_user, request)
    except (OrganizationForbidden, OrganizationConflict) as exc:
        _raise_service_error(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from None
    return _organization_response(database, organization)


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationResponse:
    organization = _get_organization(database, current_user, organization_id)
    return _organization_response(database, organization)


@router.patch("/{organization_id}", response_model=OrganizationResponse)
def update_organization(
    organization_id: int,
    request: OrganizationPatchRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationResponse:
    if not request.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one organization field must be provided",
        )
    organization = _get_organization(
        database,
        current_user,
        organization_id,
        admin_required=True,
        for_update=True,
    )
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(organization, field, value)
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization slug is already in use",
        ) from None
    database.refresh(organization)
    return _organization_response(database, organization)


@router.get(
    "/{organization_id}/settings",
    response_model=OrganizationSettings,
)
def get_organization_settings(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationSettings:
    organization = _get_organization(database, current_user, organization_id)
    return OrganizationSettings.model_validate(organization.settings or {})


@router.patch(
    "/{organization_id}/settings",
    response_model=OrganizationSettings,
)
def update_organization_settings(
    organization_id: int,
    request: OrganizationSettingsPatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationSettings:
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one setting must be provided",
        )
    organization = _get_organization(
        database,
        current_user,
        organization_id,
        admin_required=True,
        for_update=True,
    )
    current_settings = OrganizationSettings.model_validate(
        organization.settings or {}
    ).model_dump()
    current_settings.update(updates)
    try:
        validated_settings = OrganizationSettings.model_validate(current_settings)
    except ValidationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more organization settings are invalid",
        ) from None
    organization.settings = validated_settings.model_dump()
    database.commit()
    return validated_settings


@router.get(
    "/{organization_id}/members",
    response_model=list[MembershipSummary],
)
def list_organization_members(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> list[MembershipSummary]:
    _get_organization(
        database,
        current_user,
        organization_id,
        manager_required=True,
    )
    memberships = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.id)
    ).all()
    return [
        MembershipSummary(
            id=membership.id,
            user_id=membership.user_id,
            full_name=membership.user.full_name,
            email=membership.user.email,
            user_is_active=membership.user.is_active,
            role=membership.role,
            status=membership.status,
            created_at=membership.created_at,
            updated_at=membership.updated_at,
            **position_fields(membership.organization, membership.role, membership.position_key),
        )
        for membership in memberships
    ]


@router.patch(
    "/{organization_id}/members/{membership_id}",
    response_model=MembershipSummary,
)
def update_membership_role(
    organization_id: int,
    membership_id: int,
    request: MembershipRolePatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MembershipSummary:
    _get_organization(
        database,
        current_user,
        organization_id,
        admin_required=True,
        for_update=True,
    )
    try:
        membership = get_membership(database, organization_id, membership_id)
        membership = set_membership_role(
            database, membership, current_user, request.role
        )
    except (OrganizationNotFound, OrganizationForbidden, OrganizationConflict) as exc:
        _raise_service_error(exc)
    return MembershipSummary(
        id=membership.id,
        user_id=membership.user_id,
        full_name=membership.user.full_name,
        email=membership.user.email,
        user_is_active=membership.user.is_active,
        role=membership.role,
        status=membership.status,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
        **position_fields(membership.organization, membership.role, membership.position_key),
    )


def _set_membership_status(
    organization_id: int,
    membership_id: int,
    target_status: MembershipStatus,
    current_user: User,
    database: Session,
) -> MembershipSummary:
    _get_organization(
        database,
        current_user,
        organization_id,
        admin_required=True,
        for_update=True,
    )
    try:
        membership = get_membership(database, organization_id, membership_id)
        membership = set_membership_status(
            database, membership, current_user, target_status
        )
    except (OrganizationNotFound, OrganizationForbidden, OrganizationConflict) as exc:
        _raise_service_error(exc)
    return MembershipSummary(
        id=membership.id,
        user_id=membership.user_id,
        full_name=membership.user.full_name,
        email=membership.user.email,
        user_is_active=membership.user.is_active,
        role=membership.role,
        status=membership.status,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
        **position_fields(membership.organization, membership.role, membership.position_key),
    )


@router.post(
    "/{organization_id}/members/{membership_id}/deactivate",
    response_model=MembershipSummary,
)
def deactivate_membership(
    organization_id: int,
    membership_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MembershipSummary:
    return _set_membership_status(
        organization_id,
        membership_id,
        MembershipStatus.INACTIVE,
        current_user,
        database,
    )


@router.post(
    "/{organization_id}/members/{membership_id}/reactivate",
    response_model=MembershipSummary,
)
def reactivate_membership(
    organization_id: int,
    membership_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MembershipSummary:
    return _set_membership_status(
        organization_id,
        membership_id,
        MembershipStatus.ACTIVE,
        current_user,
        database,
    )
