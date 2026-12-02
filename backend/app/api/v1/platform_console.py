from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, authorize_or_http, require_action
from app.core.dependencies import require_platform_admin
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import OrganizationMembership, User
from app.db.session import get_db
from app.services import platform_admin as service
from app.services.platform_admin import AdminConflict, AdminInvalid, AdminNotFound

router = APIRouter(prefix="/api/v1/platform", tags=["platform console"])


def _context_user(action: Action):
    """Tenant-side dependency built on the central authorize() check.

    v2: Harbour HQ gets no bypass here. These organization-admin tools are for
    the workspace's own owner and co-admins only.
    """
    check = require_action(action)

    def dependency(context: AccessContext = Depends(check)) -> User:
        return context.user

    return dependency


_require_manage_admins = _context_user(Action.MANAGE_ADMINS)
_require_edit_settings = _context_user(Action.EDIT_SETTINGS)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool
    confirm: bool = False
    reason: str | None = Field(default=None, max_length=300)


class MembershipChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MembershipRole | None = None
    status: MembershipStatus | None = None
    confirm: bool = False


class SettingsChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any]

class PlatformOrgCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    organization_type: OrganizationType
    slug: str | None = Field(default=None, max_length=80)
    description: str | None = None
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    timezone: str | None = None
    preset: str | None = None
    is_active: bool = True
    admin_user_id: int | None = None
    admin_invite_email: str | None = None
    admin_invite_name: str | None = None


class PlatformOrgUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    organization_type: OrganizationType | None = None
    description: str | None = None
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    timezone: str | None = None


class SubscriptionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: str | None = Field(default=None, max_length=40)
    subscription_status: str | None = Field(default=None, max_length=20)
    extend_trial_days: int | None = Field(default=None, ge=1, le=90)


class AdminAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int
    confirm: bool = True


class AdminInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    full_name: str | None = None



def _run(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except AdminNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None
    except AdminConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from None
    except AdminInvalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.message) from None


def _require_confirm(confirm: bool) -> None:
    if not confirm:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "This action requires explicit confirmation"
        )


@router.get("/stats")
def stats(
    _admin: User = Depends(require_platform_admin), database: Session = Depends(get_db)
):
    return service.dashboard_stats(database)


@router.get("/operations")
def operations(
    _admin: User = Depends(require_platform_admin), database: Session = Depends(get_db)
):
    return service.operations_report(database)


@router.get("/organizations")
def organizations(
    q: str | None = Query(default=None, max_length=100),
    organization_type: OrganizationType | None = None,
    is_active: bool | None = None,
    sort: Literal["name", "created_at", "type"] = "name",
    direction: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return service.list_organizations(
        database,
        query=q.strip() if q else None,
        organization_type=organization_type.value if organization_type else None,
        is_active=is_active,
        sort=sort,
        direction=direction,
        limit=limit,
        offset=offset,
    )


@router.get("/organizations/{organization_id}")
def organization(
    organization_id: int,
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _run(service.organization_detail, database, organization_id)


@router.post("/organizations/{organization_id}/status")
def change_organization_status(
    organization_id: int,
    request: StatusChange,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    _require_confirm(request.confirm)
    try:
        return service.set_organization_active(
            database, admin, organization_id, request.is_active, request.reason
        )
    except AdminConflict as exc:
        service.record_failure(
            database, admin, "ORGANIZATION_STATUS_CHANGE", "ORGANIZATION",
            organization_id, exc.message, organization_id=organization_id,
        )
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from None
    except AdminNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None


@router.get("/audit-logs")
def audit_logs(
    q: str | None = Query(default=None, max_length=100),
    actor_user_id: int | None = None,
    action: str | None = Query(default=None, max_length=100),
    organization_id: int | None = None,
    user_id: int | None = None,
    outcome: Literal["SUCCESS", "FAILURE"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return service.search_audit(
        database,
        query=q.strip() if q else None,
        actor_user_id=actor_user_id,
        action=action,
        organization_id=organization_id,
        user_id=user_id,
        outcome=outcome,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )


@router.get("/settings")
def get_settings(
    _admin: User = Depends(require_platform_admin), database: Session = Depends(get_db)
):
    return {"items": service.get_settings(database)}


@router.put("/settings")
def put_settings(
    request: SettingsChange,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return {"items": _run(service.update_settings, database, admin, request.values)}


# ---------------------------------------------------- organization lifecycle & admins
@router.post("/organizations")
def create_organization(
    request: PlatformOrgCreateRequest,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _run(
        service.create_organization,
        database,
        admin,
        name=request.name,
        organization_type=request.organization_type.value,
        slug=request.slug,
        description=request.description,
        address=request.address,
        contact_email=request.contact_email,
        contact_phone=request.contact_phone,
        timezone=request.timezone,
        preset=request.preset,
        is_active=request.is_active,
        admin_user_id=request.admin_user_id,
        admin_invite_email=request.admin_invite_email,
        admin_invite_name=request.admin_invite_name,
    )


@router.patch("/organizations/{organization_id}")
def update_organization(
    organization_id: int,
    request: PlatformOrgUpdateRequest,
    admin: User = Depends(_require_edit_settings),
    database: Session = Depends(get_db),
):
    return _run(
        service.update_organization,
        database,
        admin,
        organization_id,
        name=request.name,
        organization_type=request.organization_type.value if request.organization_type else None,
        description=request.description,
        address=request.address,
        contact_email=request.contact_email,
        contact_phone=request.contact_phone,
        timezone=request.timezone,
    )


@router.get("/plans")
def plans_catalog(_admin: User = Depends(require_platform_admin)):
    from app.core.plans import TRIAL_DAYS, catalog

    return {"plans": catalog(), "trial_days": TRIAL_DAYS}


@router.patch("/organizations/{organization_id}/subscription")
def change_subscription(
    organization_id: int,
    request: SubscriptionChange,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _run(
        service.set_subscription,
        database,
        admin,
        organization_id,
        plan=request.plan,
        subscription_status=request.subscription_status,
        extend_trial_days=request.extend_trial_days,
    )


@router.get("/organizations/{organization_id}/admins")
def get_organization_admins(
    organization_id: int,
    _admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    return _run(service.list_organization_admins, database, organization_id)


@router.get("/organizations/{organization_id}/eligible-users")
def get_eligible_admin_users(
    organization_id: int,
    q: str | None = Query(default=None, max_length=100),
    _admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    return _run(service.list_eligible_admin_users, database, organization_id, q)


@router.post("/organizations/{organization_id}/admins/assign")
def assign_organization_admin(
    organization_id: int,
    request: AdminAssignRequest,
    admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    _require_confirm(request.confirm)
    return _run(
        service.assign_organization_admin, database, admin, organization_id, request.user_id
    )


@router.delete("/organizations/{organization_id}/admins/{membership_id}")
def remove_organization_admin(
    organization_id: int,
    membership_id: int,
    force: bool = Query(default=False),
    confirm: bool = Query(default=False),
    admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    _require_confirm(confirm)
    return _run(
        service.remove_organization_admin,
        database,
        admin,
        organization_id,
        membership_id,
        force,
    )


@router.post("/organizations/{organization_id}/admins/invite")
def invite_organization_admin(
    organization_id: int,
    request: AdminInviteRequest,
    admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    return _run(
        service.invite_organization_admin,
        database,
        admin,
        organization_id,
        request.email,
        request.full_name,
    )


@router.post("/organizations/{organization_id}/admins/invitations/{invitation_id}/resend")
def resend_admin_invitation(
    organization_id: int,
    invitation_id: int,
    admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    from app.services.invitations import invite_url, resend_invitation
    try:
        inv, token = resend_invitation(database, organization_id, admin, invitation_id)
        inv_url = invite_url(token)
        return {
            "id": inv.id,
            "email": inv.email,
            "token": token,
            "invite_url": inv_url,
            "invite_path": f"/invite/{token}",
        }
    except Exception as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


@router.post("/organizations/{organization_id}/admins/invitations/{invitation_id}/revoke")
def revoke_admin_invitation(
    organization_id: int,
    invitation_id: int,
    admin: User = Depends(_require_manage_admins),
    database: Session = Depends(get_db),
):
    from app.services.invitations import revoke_invitation
    try:
        inv = revoke_invitation(database, organization_id, admin, invitation_id)
        return {"id": inv.id, "email": inv.email, "status": inv.status.value}
    except Exception as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None




# ---------------------------------------------------- owner-approved support views
# HQ may look inside a workspace only while its owner has an open support grant.
# Everything here is read-only, and every call (including refused writes) is
# written to the workspace's support log, which its owner and co-admins can read.
def _support_context(
    organization_id: int,
    request: Request,
    current_user: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
) -> AccessContext:
    return authorize_or_http(database, current_user, organization_id, Action.HQ_SUPPORT_VIEW)


def _log_support(database: Session, context: AccessContext, request: Request, status_code: int) -> None:
    from app.services.owner import record_support_event

    record_support_event(
        database, context.support_grant, context.user, request.method, request.url.path, status_code
    )


@router.get("/organizations/{organization_id}/support/overview")
def support_overview(
    organization_id: int,
    request: Request,
    context: AccessContext = Depends(_support_context),
    database: Session = Depends(get_db),
):
    from sqlalchemy import func, select

    from app.db.models import Building, MaintenanceRequest, OrganizationMembership

    members = database.execute(
        select(OrganizationMembership.id, User.full_name, OrganizationMembership.role, OrganizationMembership.status)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.role, User.full_name)
    ).all()
    requests_by_status = dict(
        database.execute(
            select(MaintenanceRequest.status, func.count(MaintenanceRequest.id))
            .where(MaintenanceRequest.organization_id == organization_id)
            .group_by(MaintenanceRequest.status)
        ).all()
    )
    buildings = database.scalar(
        select(func.count(Building.id)).where(Building.organization_id == organization_id)
    )
    payload = {
        "organization_id": organization_id,
        "organization_name": context.organization.name,
        "support_grant": {
            "id": context.support_grant.id,
            "expires_at": context.support_grant.expires_at,
            "reason": context.support_grant.reason,
        },
        "members": [
            {"membership_id": mid, "full_name": name, "role": role.value, "status": st.value}
            for mid, name, role, st in members
        ],
        "maintenance_requests_by_status": {
            (k.value if hasattr(k, "value") else str(k)): int(v) for k, v in requests_by_status.items()
        },
        "building_count": int(buildings or 0),
    }
    _log_support(database, context, request, 200)
    return payload


@router.api_route(
    "/organizations/{organization_id}/support/{rest:path}",
    methods=["POST", "PUT", "PATCH", "DELETE"],
)
def support_write_refused(
    organization_id: int,
    rest: str,
    request: Request,
    context: AccessContext = Depends(_support_context),
    database: Session = Depends(get_db),
):
    _log_support(database, context, request, 403)
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Support access is read-only")


# ------------------------------------------------------------------ dashboards
# Only Harbour HQ changes a workspace's dashboards (layouts per role, section
# labels, switched-off features and the workspace type preset). Workspace
# members can read them but not change them. Every change is audit-logged.

from app.api.v1.experience import _call as _experience_call, _dump as _experience_dump  # noqa: E402
from app.schemas.experience import (  # noqa: E402
    ExperienceSettingsPatch,
    LayoutRequest,
    PresetChangeRequest,
    RoleName,
)
from app.services import experience as experience_service  # noqa: E402


@router.get("/organizations/{organization_id}/experience")
def hq_get_experience(
    organization_id: int,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(experience_service.get_experience, database, organization_id, admin, hq=True)


@router.put("/organizations/{organization_id}/experience/layouts/{role}")
def hq_save_layout(
    organization_id: int,
    role: RoleName,
    request: LayoutRequest,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(
        experience_service.save_draft,
        database, organization_id, admin, role, _experience_dump(request.sections), hq=True,
    )


@router.post("/organizations/{organization_id}/experience/layouts/{role}/publish")
def hq_publish_layout(
    organization_id: int,
    role: RoleName,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(experience_service.publish_layout, database, organization_id, admin, role, hq=True)


@router.post("/organizations/{organization_id}/experience/layouts/{role}/reset")
def hq_reset_layout(
    organization_id: int,
    role: RoleName,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(experience_service.reset_layout, database, organization_id, admin, role, hq=True)


@router.patch("/organizations/{organization_id}/experience/settings")
def hq_update_settings(
    organization_id: int,
    request: ExperienceSettingsPatch,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(
        experience_service.update_settings,
        database, organization_id, admin,
        labels=request.labels, disabled_features=request.disabled_features, hq=True,
    )


@router.post("/organizations/{organization_id}/experience/preset")
def hq_change_preset(
    organization_id: int,
    request: PresetChangeRequest,
    admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    return _experience_call(
        experience_service.change_preset,
        database, organization_id, admin,
        preset=request.preset, strategy=request.strategy, confirm=request.confirm, hq=True,
    )
