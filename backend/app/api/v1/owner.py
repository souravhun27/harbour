"""Owner area and support-access endpoints (Harbour v2, Stage 1).

Each endpoint declares the action it needs; the decision is made by the central
``authorize()`` function through :func:`app.core.authz.require_action`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, require_action
from app.db.session import get_db
from app.schemas.auth import _EMAIL_PATTERN
from app.services import owner as service
from app.services.owner import OwnerActionInvalid, OwnerTargetNotFound

router = APIRouter()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BillingPatch(_Strict):
    billing_contact_email: str | None = Field(default=None, max_length=320)

    @field_validator("billing_contact_email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        clean = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(clean):
            raise ValueError("Enter a valid email address")
        return clean


class MembershipTarget(_Strict):
    membership_id: int


class TransferRequest(_Strict):
    membership_id: int
    password: str = Field(min_length=1, max_length=128)


class DeletionRequest(_Strict):
    confirm_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class SupportGrantRequest(_Strict):
    hours: int = Field(default=service.SUPPORT_DEFAULT_HOURS, ge=1, le=service.SUPPORT_MAX_HOURS)
    reason: str = Field(min_length=3, max_length=300)


def _run(function, *args) -> Any:
    try:
        return function(*args)
    except OwnerActionInvalid as error:
        raise HTTPException(error.status_code, error.message) from None
    except OwnerTargetNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None


# ----------------------------------------------------------------- overview
@router.get("/{organization_id}/owner")
def owner_overview(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.MANAGE_BACKUP_OWNER)),
    database: Session = Depends(get_db),
):
    return service.owner_overview(database, context.organization)


# ----------------------------------------------------------------- billing
@router.get("/{organization_id}/billing")
def get_billing(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.BILLING)),
):
    return service.billing_view(context.organization)


@router.patch("/{organization_id}/billing")
def patch_billing(
    organization_id: int,
    request: BillingPatch,
    context: AccessContext = Depends(require_action(Action.BILLING)),
    database: Session = Depends(get_db),
):
    return service.update_billing(
        database, context.organization, context.user, request.billing_contact_email
    )


# ----------------------------------------------------------------- backup owner
@router.put("/{organization_id}/backup-owner")
def put_backup_owner(
    organization_id: int,
    request: MembershipTarget,
    context: AccessContext = Depends(require_action(Action.MANAGE_BACKUP_OWNER)),
    database: Session = Depends(get_db),
):
    return _run(
        service.set_backup_owner, database, context.organization, context.user, request.membership_id
    )


@router.delete("/{organization_id}/backup-owner")
def delete_backup_owner(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.MANAGE_BACKUP_OWNER)),
    database: Session = Depends(get_db),
):
    return service.clear_backup_owner(database, context.organization, context.user)


# ----------------------------------------------------------------- transfer
@router.post("/{organization_id}/ownership/transfer")
def transfer(
    organization_id: int,
    request: TransferRequest,
    context: AccessContext = Depends(require_action(Action.TRANSFER_OWNERSHIP)),
    database: Session = Depends(get_db),
):
    return _run(
        service.transfer_ownership,
        database,
        context.organization,
        context.membership,
        context.user,
        request.membership_id,
        request.password,
    )


# ----------------------------------------------------------------- export / delete
@router.get("/{organization_id}/export")
def export(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.EXPORT_WORKSPACE)),
    database: Session = Depends(get_db),
):
    return service.export_workspace(database, context.organization, context.user)


@router.post("/{organization_id}/deletion")
def request_deletion(
    organization_id: int,
    request: DeletionRequest,
    context: AccessContext = Depends(require_action(Action.DELETE_WORKSPACE)),
    database: Session = Depends(get_db),
):
    return _run(
        service.request_deletion,
        database,
        context.organization,
        context.user,
        request.confirm_name,
        request.password,
    )


@router.delete("/{organization_id}/deletion")
def cancel_deletion(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.DELETE_WORKSPACE)),
    database: Session = Depends(get_db),
):
    return _run(service.cancel_deletion, database, context.organization, context.user)


# ----------------------------------------------------------------- support access
@router.get("/{organization_id}/support-access")
def support_access_log(
    organization_id: int,
    context: AccessContext = Depends(require_action(Action.VIEW_SUPPORT_LOG)),
    database: Session = Depends(get_db),
):
    return service.support_log(database, context.organization.id)


@router.post("/{organization_id}/support-access", status_code=status.HTTP_201_CREATED)
def grant_support_access(
    organization_id: int,
    request: SupportGrantRequest,
    context: AccessContext = Depends(require_action(Action.GRANT_SUPPORT_ACCESS)),
    database: Session = Depends(get_db),
):
    return _run(
        service.grant_support_access,
        database,
        context.organization,
        context.user,
        request.hours,
        request.reason,
    )


@router.delete("/{organization_id}/support-access/{grant_id}")
def revoke_support_access(
    organization_id: int,
    grant_id: int,
    context: AccessContext = Depends(require_action(Action.GRANT_SUPPORT_ACCESS)),
    database: Session = Depends(get_db),
):
    return _run(
        service.revoke_support_access, database, context.organization, context.user, grant_id
    )
