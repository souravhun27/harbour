"""
Phase 16 — Analytics API Routes

Authorization rules:
- Platform Admin: /api/v1/platform/analytics (platform-wide)
- Manager: /api/v1/organizations/{id}/analytics (own org only)
- Staff: /api/v1/organizations/{id}/analytics/staff (own assignments only)
- Resident: /api/v1/organizations/{id}/analytics/resident (own requests only)
- CSV exports enforce same permissions as on-screen reports.
"""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.scopes import scope_for
from app.core.dependencies import (
    get_current_user,
    require_organization_role,
    require_platform_admin,
)
from app.db.enums import MANAGEMENT_ROLES, MembershipRole, Priority, RequestStatus
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import get_db
from app.services.analytics import (
    _parse_date_range,
    completion_rate,
    export_maintenance_csv,
    generate_insights,
    maintenance_by_category,
    maintenance_by_priority,
    maintenance_counts,
    organization_analytics,
    period_comparison,
    platform_analytics,
    resolution_times,
    resident_history,
    space_analytics,
    staff_personal_stats,
    staff_workload,
    volume_over_time,
)

router = APIRouter(prefix="/api/v1", tags=["analytics"])

_PRESETS = {"today", "7d", "30d", "90d", "this_month", "prev_month"}


def _range(
    preset: str | None, start: datetime | None, end: datetime | None
) -> tuple[datetime | None, datetime | None]:
    if preset is not None and preset not in _PRESETS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown date preset.")
    if preset is None and (start is None) != (end is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Provide both a start and an end date for a custom range.",
        )
    s, e = _parse_date_range(preset, start, end)
    if s is not None and e is not None and e <= s:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "The end date must be after the start date."
        )
    return s, e


def _check_filters(priority: str | None, request_status: str | None) -> None:
    if priority and priority not in {p.value for p in Priority}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown priority.")
    if request_status and request_status not in {r.value for r in RequestStatus}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown status.")


# ────────────────────────────────────────────────
# Platform Admin Analytics
# ────────────────────────────────────────────────

@router.get("/platform/analytics")
def get_platform_analytics(
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    _admin: User = Depends(require_platform_admin),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    return platform_analytics(database, s, e)


# ────────────────────────────────────────────────
# Organization Manager Analytics
# ────────────────────────────────────────────────

@router.get("/organizations/{organization_id}/analytics")
def get_organization_analytics(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    category: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    request_status: str | None = Query(default=None, alias="status"),
    room_id: int | None = Query(default=None),
    staff_membership_id: int | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(*MANAGEMENT_ROLES)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    _check_filters(priority, request_status)
    filters: dict[str, Any] = {}
    if category:
        filters["category"] = category
    if priority:
        filters["priority"] = priority
    if request_status:
        filters["status"] = request_status
    if room_id is not None:
        filters["room_id"] = room_id
    if staff_membership_id is not None:
        filters["staff_membership_id"] = staff_membership_id
    # v2 stage 3: numbers cover only the manager's working area.
    scope = scope_for(database, membership)
    if not scope.whole_organization:
        filters["scope"] = scope
    return organization_analytics(database, organization_id, s, e, **filters)


@router.get("/organizations/{organization_id}/analytics/insights")
def get_organization_insights(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(*MANAGEMENT_ROLES)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    return {
        "insights": generate_insights(
            database, organization_id, s, e, scope=scope_for(database, membership)
        )
    }


# ────────────────────────────────────────────────
# Staff Analytics
# ────────────────────────────────────────────────

@router.get("/organizations/{organization_id}/analytics/staff")
def get_staff_analytics(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(MembershipRole.STAFF)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    personal = staff_personal_stats(database, organization_id, membership.id, s, e)
    # Staff sees only their own stats
    return {
        "period": {"start": s, "end": e},
        "personal": personal,
    }


# ────────────────────────────────────────────────
# Resident Analytics
# ────────────────────────────────────────────────

@router.get("/organizations/{organization_id}/analytics/resident")
def get_resident_analytics(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(MembershipRole.RESIDENT)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    return resident_history(database, organization_id, membership.user_id, s, e)


# ────────────────────────────────────────────────
# CSV Exports
# ────────────────────────────────────────────────

@router.get("/organizations/{organization_id}/analytics/export/maintenance")
def export_maintenance(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    category: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    request_status: str | None = Query(default=None, alias="status"),
    room_id: int | None = Query(default=None),
    staff_membership_id: int | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(*MANAGEMENT_ROLES)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    _check_filters(priority, request_status)
    csv_data = export_maintenance_csv(
        database, organization_id, s, e,
        category=category,
        priority=priority,
        status=request_status,
        room_id=room_id,
        staff_membership_id=staff_membership_id,
        scope=scope_for(database, membership),
    )
    filename = f"harbour_maintenance_{organization_id}"
    if s:
        filename += f"_{s.strftime('%Y%m%d')}"
    if e:
        filename += f"_to_{e.strftime('%Y%m%d')}"
    filename += ".csv"
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/organizations/{organization_id}/analytics/export/resident")
def export_resident_maintenance(
    organization_id: int,
    preset: str | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    membership: OrganizationMembership = Depends(
        require_organization_role(MembershipRole.RESIDENT)
    ),
    database: Session = Depends(get_db),
):
    s, e = _range(preset, start, end)
    csv_data = export_maintenance_csv(
        database, organization_id, s, e,
        created_by=membership.user_id,
    )
    filename = f"my_requests_{organization_id}"
    if s:
        filename += f"_{s.strftime('%Y%m%d')}"
    filename += ".csv"
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
