"""Positions and templates endpoints (Harbour v2, Stage 2).

Access decisions come from the central ``authorize()`` (``require_action``).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, require_action
from app.core.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services import positions as service
from app.services.positions import PositionInvalid, PositionTargetNotFound

router = APIRouter()
catalog_router = APIRouter(tags=["positions and templates"])


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TemplateChange(_Strict):
    template_key: str = Field(min_length=1, max_length=30)


class PositionChange(_Strict):
    position_key: str = Field(min_length=1, max_length=40)


def _fail(error: Exception) -> HTTPException:
    if isinstance(error, PositionInvalid):
        return HTTPException(error.status_code, error.message)
    return HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")


@catalog_router.get("/api/v1/position-templates")
def list_templates(_user: User = Depends(get_current_user)):
    """The fixed catalog of templates, positions and permissions."""
    return service.catalog()


@router.get("/{organization_id}/positions")
def organization_positions(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.VIEW_POSITIONS)),
    database: Session = Depends(get_db),
):
    return service.organization_positions(database, context.organization)


@router.put("/{organization_id}/template")
def change_template(
    organization_id: int,
    request: TemplateChange,
    context: AccessContext = Depends(require_action(Action.EDIT_SETTINGS)),
    database: Session = Depends(get_db),
):
    try:
        return service.set_template(database, context.organization, context.user, request.template_key)
    except PositionInvalid as error:
        raise _fail(error) from None


@router.put("/{organization_id}/members/{membership_id}/position")
def change_position(
    organization_id: int,
    membership_id: int,
    request: PositionChange,
    context: AccessContext = Depends(require_action(Action.ASSIGN_POSITIONS)),
    database: Session = Depends(get_db),
):
    try:
        membership = service.set_position(
            database,
            context.organization,
            context.membership,
            context.user,
            membership_id,
            request.position_key,
        )
    except (PositionInvalid, PositionTargetNotFound) as error:
        raise _fail(error) from None
    return {
        "id": membership.id,
        "user_id": membership.user_id,
        "role": membership.role.value,
        "status": membership.status.value,
        **service.position_fields(context.organization, membership.role, membership.position_key),
    }
