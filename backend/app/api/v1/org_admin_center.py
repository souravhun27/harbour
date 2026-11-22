from datetime import datetime
import io
import csv
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.authz import Action, AuthorizationForbidden, AuthorizationNotFound, authorize
from app.core.dependencies import get_current_user
from app.db.enums import MembershipRole, MembershipStatus
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import get_db
from app.services import org_admin_center as service
from app.services.analytics import _sanitize_csv_value

router = APIRouter()


def require_org_admin(
    request: Request,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> tuple[Organization, OrganizationMembership | None]:
    """Owner / co-admin gate for the admin centre, via the central authorize()."""
    raw_organization_id = request.path_params.get("organization_id")
    try:
        organization_id = int(raw_organization_id)
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid organization ID") from None
    try:
        context = authorize(database, current_user, organization_id, Action.ADMIN_CENTER)
    except AuthorizationNotFound:
        if database.get(Organization, organization_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found") from None
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Access restricted: Organization Admin privileges required for this organization.",
        ) from None
    except AuthorizationForbidden:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Access restricted: Organization Admin privileges required for this organization.",
        ) from None
    return context.organization, context.membership


@router.get("/{organization_id}/admin-center/overview")
def get_admin_center_overview(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_organization_overview(database, organization_id)


@router.get("/{organization_id}/admin-center/people")
def list_admin_center_members(
    organization_id: int,
    role: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.list_members(
        database,
        organization_id,
        role=role,
        status=status,
        query=q,
        limit=limit,
        offset=offset,
    )


@router.get("/{organization_id}/admin-center/managers")
def get_admin_center_managers(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_manager_oversight(database, organization_id)


@router.get("/{organization_id}/admin-center/staff")
def get_admin_center_staff(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_staff_monitoring(database, organization_id)


@router.get("/{organization_id}/admin-center/buildings-hierarchy")
def get_admin_center_buildings(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_building_hierarchy_with_stats(database, organization_id)


@router.get("/{organization_id}/admin-center/rooms/{room_id}/history")
def get_admin_center_room_history(
    organization_id: int,
    room_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    data = service.get_room_detailed_history(database, organization_id, room_id)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
    return data


@router.get("/{organization_id}/admin-center/complaints")
def list_admin_center_complaints(
    organization_id: int,
    building_id: int | None = None,
    room_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    staff_user_id: int | None = None,
    manager_user_id: int | None = None,
    q: str | None = Query(default=None, max_length=100),
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.list_complaints_register(
        database,
        organization_id,
        building_id=building_id,
        room_id=room_id,
        status=status,
        priority=priority,
        staff_user_id=staff_user_id,
        manager_user_id=manager_user_id,
        query=q,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )


@router.get("/{organization_id}/admin-center/repair-analytics")
def get_admin_center_repair_analytics(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_repair_analytics(database, organization_id)


@router.get("/{organization_id}/admin-center/reports")
def get_admin_center_reports(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.get_organization_reports(database, organization_id)


@router.get("/{organization_id}/admin-center/activity")
def list_admin_center_activity(
    organization_id: int,
    action: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    return service.list_activity_timeline(
        database,
        organization_id,
        action=action,
        limit=limit,
        offset=offset,
    )


@router.get("/{organization_id}/admin-center/export")
def export_admin_center_report(
    organization_id: int,
    format: Literal["csv", "json"] = "csv",
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    data = service.list_complaints_register(database, organization_id, limit=500, offset=0)
    items = data.get("items", [])

    if format == "json":
        return data

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID",
        "Title",
        "Category",
        "Priority",
        "Status",
        "Reporter",
        "Building",
        "Room",
        "Assigned Staff",
        "Reported At",
        "Resolved At",
        "Active Repair Duration (Hours)",
        "Total Resolution Time (Hours)",
        "Overdue",
    ])
    for item in items:
        m = item.get("metrics", {})
        active_hours = round((m.get("active_repair_duration_seconds") or 0) / 3600, 2)
        total_hours = round((m.get("total_resolution_time_seconds") or 0) / 3600, 2)
        def text(value: object) -> str:
            # User-entered text must not be interpreted as a spreadsheet formula.
            return "" if value is None else _sanitize_csv_value(str(value))

        writer.writerow([
            item.get("id"),
            text(item.get("title")),
            text(item.get("category")),
            text(item.get("priority")),
            text(item.get("status")),
            text(item.get("reporter_name")),
            text(item.get("building_name")),
            text(item.get("room_name")),
            text(item.get("assigned_staff")),
            item.get("created_at"),
            item.get("completed_at"),
            active_hours,
            total_hours,
            "Yes" if m.get("is_overdue") else "No",
        ])

    csv_content = output.getvalue()
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=org_{organization_id}_maintenance_report.csv"},
    )


@router.get("/{organization_id}/admin-center/admins")
def get_admin_center_admins(
    organization_id: int,
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services import platform_admin
    return platform_admin.list_organization_admins(database, organization_id)


@router.post("/{organization_id}/admin-center/admins/invite")
async def invite_admin_center_admin(
    organization_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services import platform_admin
    data = await request.json()
    email = data.get("email", "")
    full_name = data.get("full_name")
    try:
        return platform_admin.invite_organization_admin(database, current_user, organization_id, email, full_name)
    except platform_admin.AdminConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from None
    except platform_admin.AdminInvalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.message) from None
    except platform_admin.AdminNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found") from None


@router.post("/{organization_id}/admin-center/admins/assign")
async def assign_admin_center_admin(
    organization_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services import platform_admin
    data = await request.json()
    user_id = data.get("user_id")
    if not user_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "user_id is required")
    try:
        return platform_admin.assign_organization_admin(database, current_user, organization_id, int(user_id))
    except platform_admin.AdminConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from None
    except platform_admin.AdminNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User or organization not found") from None


@router.delete("/{organization_id}/admin-center/admins/{membership_id}")
def remove_admin_center_admin(
    organization_id: int,
    membership_id: int,
    force: bool = Query(default=False),
    confirm: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services import platform_admin
    if not confirm:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This action requires explicit confirmation")
    try:
        return platform_admin.remove_organization_admin(database, current_user, organization_id, membership_id, force)
    except platform_admin.AdminConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, exc.message) from None
    except platform_admin.AdminNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership not found") from None


@router.post("/{organization_id}/admin-center/admins/invitations/{invitation_id}/resend")
def resend_admin_center_invitation(
    organization_id: int,
    invitation_id: int,
    current_user: User = Depends(get_current_user),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services.invitations import invite_url, resend_invitation
    try:
        inv, token = resend_invitation(database, organization_id, current_user, invitation_id)
        inv_url = invite_url(token)
        return {"id": inv.id, "email": inv.email, "token": token, "invite_url": inv_url, "invite_path": f"/invite/{token}"}
    except Exception as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None


@router.post("/{organization_id}/admin-center/admins/invitations/{invitation_id}/revoke")
def revoke_admin_center_invitation(
    organization_id: int,
    invitation_id: int,
    current_user: User = Depends(get_current_user),
    auth_data: tuple[Organization, OrganizationMembership | None] = Depends(require_org_admin),
    database: Session = Depends(get_db),
):
    from app.services.invitations import revoke_invitation
    try:
        inv = revoke_invitation(database, organization_id, current_user, invitation_id)
        return {"id": inv.id, "email": inv.email, "status": inv.status.value}
    except Exception as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
