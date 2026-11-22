"""Working-area (scope) endpoints (Harbour v2, Stage 3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, require_action
from app.core.scopes import scope_for
from app.db.models import OrganizationMembership
from app.db.session import get_db
from app.services import scopes as service
from app.services.scopes import ScopeInvalid, ScopeTargetNotFound

router = APIRouter()


class ScopeChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    whole_organization: bool = False
    common_areas: bool = False
    building_ids: list[int] = Field(default_factory=list, max_length=200)
    floor_ids: list[int] = Field(default_factory=list, max_length=500)


def _member(database: Session, organization_id: int, membership_id: int) -> OrganizationMembership:
    membership = database.get(OrganizationMembership, membership_id)
    if membership is None or membership.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    return membership


@router.get("/{organization_id}/my-area")
def my_area(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.VIEW_ORGANIZATION)),
    database: Session = Depends(get_db),
):
    return service.scope_view(database, organization_id, context.membership)


@router.get("/{organization_id}/area-options")
def area_options(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.ASSIGN_SCOPES)),
    database: Session = Depends(get_db),
):
    return service.area_options(database, organization_id, scope_for(database, context.membership))


@router.get("/{organization_id}/members/{membership_id}/area")
def member_area(
    organization_id: int,
    membership_id: int,
    context: AccessContext = Depends(require_action(Action.VIEW_MEMBERS)),
    database: Session = Depends(get_db),
):
    return service.scope_view(database, organization_id, _member(database, organization_id, membership_id))


@router.put("/{organization_id}/members/{membership_id}/area")
def change_member_area(
    organization_id: int,
    membership_id: int,
    request: ScopeChange,
    context: AccessContext = Depends(require_action(Action.ASSIGN_SCOPES)),
    database: Session = Depends(get_db),
):
    try:
        return service.set_scope(
            database,
            context.organization,
            context.membership,
            context.user,
            membership_id,
            whole_organization=request.whole_organization,
            common_areas=request.common_areas,
            building_ids=request.building_ids,
            floor_ids=request.floor_ids,
        )
    except ScopeInvalid as error:
        raise HTTPException(error.status_code, error.message) from None
    except ScopeTargetNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found") from None
