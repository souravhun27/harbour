from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_platform_admin
from app.db.models import Organization, User
from app.db.session import get_db
from app.schemas.organization import (
    OrganizationListResponse,
    OrganizationResponse,
    OrganizationStatusPatch,
)
from app.services.organizations import (
    OrganizationNotFound,
    get_accessible_organization,
    organization_response_data,
)


from app.services.platform_admin import record_audit
router = APIRouter(prefix="/api/v1/admin/organizations", tags=["platform administration"])


def _organization_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Organization not found",
    )


@router.get("", response_model=OrganizationListResponse)
def list_organizations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
) -> OrganizationListResponse:
    total = int(database.scalar(select(func.count(Organization.id))) or 0)
    organizations = database.scalars(
        select(Organization)
        .order_by(Organization.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return OrganizationListResponse(
        items=[
            OrganizationResponse.model_validate(
                organization_response_data(database, organization)
            )
            for organization in organizations
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization_as_admin(
    organization_id: int,
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
) -> OrganizationResponse:
    try:
        organization = get_accessible_organization(
            database,
            _admin,
            organization_id,
            platform_admin_allowed=True,
        )
    except OrganizationNotFound:
        raise _organization_not_found() from None
    return OrganizationResponse.model_validate(
        organization_response_data(database, organization)
    )


@router.patch(
    "/{organization_id}/status",
    response_model=OrganizationResponse,
)
def update_organization_status(
    organization_id: int,
    request: OrganizationStatusPatch,
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
) -> OrganizationResponse:
    organization = database.scalar(
        select(Organization)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    if organization is None:
        raise _organization_not_found()
    if organization.is_active != request.is_active:
        record_audit(
            database,
            _admin,
            "ORGANIZATION_REACTIVATED" if request.is_active else "ORGANIZATION_SUSPENDED",
            "ORGANIZATION",
            organization.id,
            f"Organization {organization.name} "
            f"{'reactivated' if request.is_active else 'suspended'}",
            organization_id=organization.id,
        )
    organization.is_active = request.is_active
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization status could not be updated",
        ) from None
    database.refresh(organization)
    return OrganizationResponse.model_validate(
        organization_response_data(database, organization)
    )
