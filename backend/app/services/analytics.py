"""
Phase 16 — Operations Intelligence & Analytics Service

Metric Definitions
==================
- Completion Rate = completed / (completed + cancelled + open + assigned + in_progress + on_hold)
  i.e. completed / total_in_period
- Resolution Time = completed_at - created_at (only for requests with both timestamps)
- Average Resolution Time = SUM(resolution_times) / COUNT(completed_with_timestamps)
- Median Resolution Time = middle value of sorted resolution times
- Overdue Rate = not applicable (no due_date field exists in MaintenanceRequest)
- Backlog = requests in non-terminal status (OPEN, ASSIGNED, IN_PROGRESS, ON_HOLD)

Date Semantics
==============
- Date filters apply to MaintenanceRequest.created_at unless otherwise noted.
- Resolution time uses created_at → completed_at.
- Period comparisons use equivalent-length windows ending at filter boundaries.

All calculations use UTC timestamps consistent with the application's UTCDateTime type.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select, and_, literal, true
from sqlalchemy.orm import Session

from app.db.enums import (
    AssignmentStatus,
    BookingStatus,
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    Priority,
    RequestStatus,
)
from app.db.models import (
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    Room,
    RoomBooking,
    User,
)


# ────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(UTC)


def _count(database: Session, stmt) -> int:
    return int(database.scalar(stmt) or 0)


_TERMINAL = {RequestStatus.COMPLETED, RequestStatus.CANCELLED}
_BACKLOG = {
    RequestStatus.OPEN,
    RequestStatus.ASSIGNED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.ON_HOLD,
}


def _parse_date_range(
    preset: str | None,
    start: datetime | None,
    end: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Return (start_utc, end_utc) based on preset or explicit range."""
    now = _now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if preset == "today":
        return today_start, now
    if preset == "7d":
        return now - timedelta(days=7), now
    if preset == "30d":
        return now - timedelta(days=30), now
    if preset == "90d":
        return now - timedelta(days=90), now
    if preset == "this_month":
        month_start = today_start.replace(day=1)
        return month_start, now
    if preset == "prev_month":
        first_of_this = today_start.replace(day=1)
        last_of_prev = first_of_this - timedelta(days=1)
        first_of_prev = last_of_prev.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end_of_prev = first_of_this
        return first_of_prev, end_of_prev
    if start and end:
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        if end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        return start, end
    return None, None


def _previous_period(
    start: datetime | None, end: datetime | None
) -> tuple[datetime | None, datetime | None]:
    """Compute the equivalent previous period for comparison."""
    if start is None or end is None:
        return None, None
    delta = end - start
    if delta.total_seconds() <= 0:
        return None, None
    return start - delta, start


def _safe_pct_change(current: float, previous: float) -> float | None:
    """Percentage change, handling zero denominators."""
    if previous == 0:
        return None
    return round(((current - previous) / previous) * 100, 1)


def _sanitize_csv_value(value: str) -> str:
    """Prevent spreadsheet formula injection in CSV cells."""
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


# ────────────────────────────────────────────────────────────
# Core Metrics — Organization-scoped
# ────────────────────────────────────────────────────────────

def _base_conditions(
    organization_id: int,
    start: datetime | None,
    end: datetime | None,
    *,
    category: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    room_id: int | None = None,
    staff_membership_id: int | None = None,
    created_by: int | None = None,
    date_column=None,
    scope=None,
) -> list:
    """Build filter conditions for maintenance queries.

    ``scope`` (v2 stage 3) limits results to the caller's working area.
    """
    col = date_column if date_column is not None else MaintenanceRequest.created_at
    conditions = [MaintenanceRequest.organization_id == organization_id]
    if start is not None:
        conditions.append(col >= start)
    if end is not None:
        conditions.append(col < end)
    if category:
        conditions.append(MaintenanceRequest.category == category)
    if priority:
        conditions.append(MaintenanceRequest.priority == priority)
    if status:
        conditions.append(MaintenanceRequest.status == status)
    if room_id is not None:
        conditions.append(MaintenanceRequest.room_id == room_id)
    if created_by is not None:
        conditions.append(MaintenanceRequest.created_by == created_by)
    if scope is not None and not scope.whole_organization:
        conditions.append(scope.request_condition(organization_id))
    if staff_membership_id is not None:
        conditions.append(
            MaintenanceRequest.id.in_(
                select(MaintenanceAssignment.maintenance_request_id).where(
                    MaintenanceAssignment.organization_id == organization_id,
                    MaintenanceAssignment.assigned_staff_membership_id == staff_membership_id,
                )
            )
        )
    return conditions


def maintenance_counts(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> dict[str, int]:
    """Count requests by status within the given filters."""
    conds = _base_conditions(organization_id, start, end, **filters)
    rows = database.execute(
        select(
            MaintenanceRequest.status,
            func.count(MaintenanceRequest.id),
        )
        .where(*conds)
        .group_by(MaintenanceRequest.status)
    ).all()
    result = {s.value: 0 for s in RequestStatus}
    for status_val, count in rows:
        key = status_val.value if hasattr(status_val, "value") else str(status_val)
        result[key] = count
    total = sum(result.values())
    backlog = sum(result.get(s.value, 0) for s in _BACKLOG)
    return {**result, "total": total, "backlog": backlog}


def maintenance_by_priority(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> dict[str, int]:
    conds = _base_conditions(organization_id, start, end, **filters)
    rows = database.execute(
        select(MaintenanceRequest.priority, func.count(MaintenanceRequest.id))
        .where(*conds)
        .group_by(MaintenanceRequest.priority)
    ).all()
    result = {p.value: 0 for p in Priority}
    for priority_val, count in rows:
        key = priority_val.value if hasattr(priority_val, "value") else str(priority_val)
        result[key] = count
    return result


def maintenance_by_category(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> list[dict[str, Any]]:
    conds = _base_conditions(organization_id, start, end, **filters)
    rows = database.execute(
        select(MaintenanceRequest.category, func.count(MaintenanceRequest.id))
        .where(*conds)
        .group_by(MaintenanceRequest.category)
        .order_by(func.count(MaintenanceRequest.id).desc())
    ).all()
    return [{"category": cat, "count": cnt} for cat, cnt in rows]


def resolution_times(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> dict[str, Any]:
    """
    Resolution time = completed_at - created_at for completed requests.
    Only requests with a non-null completed_at are included.
    """
    conds = _base_conditions(organization_id, start, end, **filters)
    conds.append(MaintenanceRequest.status == RequestStatus.COMPLETED)
    conds.append(MaintenanceRequest.completed_at.is_not(None))

    # Get all resolution times in seconds
    rows = database.execute(
        select(
            MaintenanceRequest.created_at,
            MaintenanceRequest.completed_at,
        ).where(*conds)
    ).all()

    if not rows:
        return {
            "count": 0,
            "average_hours": None,
            "median_hours": None,
            "min_hours": None,
            "max_hours": None,
        }

    durations_hours = []
    for created, completed in rows:
        if created and completed:
            delta = (completed - created).total_seconds() / 3600.0
            if delta >= 0:
                durations_hours.append(delta)

    if not durations_hours:
        return {
            "count": 0,
            "average_hours": None,
            "median_hours": None,
            "min_hours": None,
            "max_hours": None,
        }

    durations_hours.sort()
    n = len(durations_hours)
    median = (
        durations_hours[n // 2]
        if n % 2 == 1
        else (durations_hours[n // 2 - 1] + durations_hours[n // 2]) / 2
    )

    return {
        "count": n,
        "average_hours": round(sum(durations_hours) / n, 1),
        "median_hours": round(median, 1),
        "min_hours": round(min(durations_hours), 1),
        "max_hours": round(max(durations_hours), 1),
    }


def completion_rate(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> dict[str, Any]:
    """
    Completion rate = completed_count / total_count
    Numerator: requests with status COMPLETED in the period.
    Denominator: all requests created in the period.
    """
    counts = maintenance_counts(database, organization_id, start, end, **filters)
    total = counts["total"]
    completed = counts.get(RequestStatus.COMPLETED.value, 0)
    if total == 0:
        return {"completed": 0, "total": 0, "rate": None}
    return {
        "completed": completed,
        "total": total,
        "rate": round(completed / total * 100, 1),
    }


def volume_over_time(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> list[dict[str, Any]]:
    """Request volume grouped by date (day)."""
    conds = _base_conditions(organization_id, start, end, **filters)
    # SQLite date function
    date_expr = func.date(MaintenanceRequest.created_at)
    rows = database.execute(
        select(date_expr.label("day"), func.count(MaintenanceRequest.id))
        .where(*conds)
        .group_by(date_expr)
        .order_by(date_expr)
    ).all()
    return [{"date": str(day), "count": cnt} for day, cnt in rows]


# ────────────────────────────────────────────────────────────
# Staff Workload Metrics
# ────────────────────────────────────────────────────────────

def staff_workload(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    scope=None,
) -> list[dict[str, Any]]:
    """Workload per staff member: active, completed, total assignments."""
    base = [
        MaintenanceAssignment.organization_id == organization_id,
    ]
    if scope is not None and not scope.whole_organization:
        base.append(
            MaintenanceAssignment.maintenance_request_id.in_(
                select(MaintenanceRequest.id).where(
                    MaintenanceRequest.organization_id == organization_id,
                    scope.request_condition(organization_id),
                )
            )
        )
    if start:
        base.append(MaintenanceAssignment.assigned_at >= start)
    if end:
        base.append(MaintenanceAssignment.assigned_at < end)

    rows = database.execute(
        select(
            MaintenanceAssignment.assigned_staff_membership_id,
            User.full_name,
            func.count(MaintenanceAssignment.id).label("total"),
            func.sum(
                case(
                    (MaintenanceAssignment.status.in_([
                        AssignmentStatus.ACTIVE,
                        AssignmentStatus.ACCEPTED,
                    ]), 1),
                    else_=0,
                )
            ).label("active"),
            func.sum(
                case(
                    (MaintenanceAssignment.status == AssignmentStatus.COMPLETED, 1),
                    else_=0,
                )
            ).label("completed"),
        )
        .join(
            OrganizationMembership,
            and_(
                OrganizationMembership.id == MaintenanceAssignment.assigned_staff_membership_id,
                OrganizationMembership.organization_id == MaintenanceAssignment.organization_id,
            ),
        )
        .join(User, User.id == OrganizationMembership.user_id)
        .where(*base)
        .group_by(
            MaintenanceAssignment.assigned_staff_membership_id,
            User.full_name,
        )
        .order_by(func.count(MaintenanceAssignment.id).desc())
    ).all()

    return [
        {
            "membership_id": mid,
            "staff_name": name,
            "total_assignments": total,
            "active_assignments": int(active or 0),
            "completed_assignments": int(completed or 0),
        }
        for mid, name, total, active, completed in rows
    ]


def staff_personal_stats(
    database: Session,
    organization_id: int,
    membership_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """Stats for a specific staff member."""
    base = [
        MaintenanceAssignment.organization_id == organization_id,
        MaintenanceAssignment.assigned_staff_membership_id == membership_id,
    ]
    if start:
        base.append(MaintenanceAssignment.assigned_at >= start)
    if end:
        base.append(MaintenanceAssignment.assigned_at < end)

    total = _count(database, select(func.count(MaintenanceAssignment.id)).where(*base))
    active = _count(
        database,
        select(func.count(MaintenanceAssignment.id)).where(
            *base,
            MaintenanceAssignment.status.in_([AssignmentStatus.ACTIVE, AssignmentStatus.ACCEPTED]),
        ),
    )
    completed = _count(
        database,
        select(func.count(MaintenanceAssignment.id)).where(
            *base, MaintenanceAssignment.status == AssignmentStatus.COMPLETED,
        ),
    )

    # Resolution times for this staff's completed requests
    completed_requests = database.execute(
        select(MaintenanceRequest.created_at, MaintenanceRequest.completed_at)
        .join(
            MaintenanceAssignment,
            and_(
                MaintenanceAssignment.maintenance_request_id == MaintenanceRequest.id,
                MaintenanceAssignment.organization_id == MaintenanceRequest.organization_id,
            ),
        )
        .where(
            MaintenanceAssignment.organization_id == organization_id,
            MaintenanceAssignment.assigned_staff_membership_id == membership_id,
            MaintenanceAssignment.status == AssignmentStatus.COMPLETED,
            MaintenanceRequest.status == RequestStatus.COMPLETED,
            MaintenanceRequest.completed_at.is_not(None),
            *([MaintenanceAssignment.assigned_at >= start] if start else []),
            *([MaintenanceAssignment.assigned_at < end] if end else []),
        )
    ).all()

    resolution_hours = []
    for created, comp in completed_requests:
        if created and comp:
            h = (comp - created).total_seconds() / 3600.0
            if h >= 0:
                resolution_hours.append(h)

    avg_hours = round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None

    return {
        "total_assignments": total,
        "active_assignments": active,
        "completed_assignments": completed,
        "average_resolution_hours": avg_hours,
    }


# ────────────────────────────────────────────────────────────
# Spaces Analytics
# ────────────────────────────────────────────────────────────

def space_analytics(
    database: Session,
    organization_id: int,
    scope=None,
) -> dict[str, Any]:
    """Space counts and maintenance volume per space (inside ``scope`` if given)."""
    in_scope = scope.room_condition() if scope is not None else true()
    total = _count(
        database,
        select(func.count(Room.id)).where(Room.organization_id == organization_id, in_scope),
    )
    active = _count(
        database,
        select(func.count(Room.id)).where(
            Room.organization_id == organization_id, Room.is_active.is_(True), in_scope
        ),
    )
    bookable = _count(
        database,
        select(func.count(Room.id)).where(
            Room.organization_id == organization_id,
            Room.is_bookable.is_(True),
            Room.is_active.is_(True),
            in_scope,
        ),
    )

    # Room type distribution
    type_rows = database.execute(
        select(Room.room_type, func.count(Room.id))
        .where(Room.organization_id == organization_id, in_scope)
        .group_by(Room.room_type)
    ).all()
    by_type = {str(rt): cnt for rt, cnt in type_rows}

    # Top rooms by maintenance requests
    top_rooms = database.execute(
        select(
            Room.id,
            Room.name,
            func.count(MaintenanceRequest.id).label("request_count"),
        )
        .outerjoin(
            MaintenanceRequest,
            and_(
                MaintenanceRequest.room_id == Room.id,
                MaintenanceRequest.organization_id == Room.organization_id,
            ),
        )
        .where(Room.organization_id == organization_id, in_scope)
        .group_by(Room.id, Room.name)
        .order_by(func.count(MaintenanceRequest.id).desc())
        .limit(10)
    ).all()

    return {
        "total": total,
        "active": active,
        "inactive": total - active,
        "bookable": bookable,
        "by_type": by_type,
        "top_maintenance_rooms": [
            {"room_id": rid, "room_name": rn, "request_count": rc}
            for rid, rn, rc in top_rooms
        ],
    }


# ────────────────────────────────────────────────────────────
# Period Comparison
# ────────────────────────────────────────────────────────────

def period_comparison(
    database: Session,
    organization_id: int,
    start: datetime | None,
    end: datetime | None,
    **filters,
) -> dict[str, Any]:
    """Compare current period with previous equivalent period."""
    prev_start, prev_end = _previous_period(start, end)

    current_counts = maintenance_counts(database, organization_id, start, end, **filters)
    current_completion = completion_rate(database, organization_id, start, end, **filters)
    current_resolution = resolution_times(database, organization_id, start, end, **filters)

    result: dict[str, Any] = {
        "current_period": {"start": start, "end": end},
        "current": {
            "total": current_counts["total"],
            "backlog": current_counts["backlog"],
            "completed": current_counts.get(RequestStatus.COMPLETED.value, 0),
            "completion_rate": current_completion["rate"],
            "avg_resolution_hours": current_resolution["average_hours"],
        },
        "previous_period": None,
        "previous": None,
        "changes": None,
    }

    if prev_start and prev_end:
        prev_counts = maintenance_counts(database, organization_id, prev_start, prev_end, **filters)
        prev_completion = completion_rate(database, organization_id, prev_start, prev_end, **filters)
        prev_resolution = resolution_times(database, organization_id, prev_start, prev_end, **filters)

        prev_data = {
            "total": prev_counts["total"],
            "backlog": prev_counts["backlog"],
            "completed": prev_counts.get(RequestStatus.COMPLETED.value, 0),
            "completion_rate": prev_completion["rate"],
            "avg_resolution_hours": prev_resolution["average_hours"],
        }
        result["previous_period"] = {"start": prev_start, "end": prev_end}
        result["previous"] = prev_data

        changes: dict[str, Any] = {}
        for key in ("total", "backlog", "completed"):
            curr_val = result["current"][key]
            prev_val = prev_data[key]
            changes[key] = {
                "absolute": curr_val - prev_val,
                "percentage": _safe_pct_change(curr_val, prev_val),
            }
        result["changes"] = changes

    return result


# ────────────────────────────────────────────────────────────
# Insights Engine (Rule-based, deterministic)
# ────────────────────────────────────────────────────────────

def generate_insights(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    scope=None,
) -> list[dict[str, Any]]:
    """
    Deterministic, rule-based insights from actual data.
    Each insight has: title, explanation, severity, metric, rule, timestamp.
    """
    insights: list[dict[str, Any]] = []
    now = _now()

    # Use 30-day window if no range specified
    effective_start = start or (now - timedelta(days=30))
    effective_end = end or now

    # ── Rule 1: Growing backlog ──
    prev_start, prev_end = _previous_period(effective_start, effective_end)
    if prev_start and prev_end:
        current_counts = maintenance_counts(database, organization_id, effective_start, effective_end, scope=scope)
        prev_counts = maintenance_counts(database, organization_id, prev_start, prev_end, scope=scope)

        current_backlog = current_counts["backlog"]
        prev_backlog = prev_counts["backlog"]

        if prev_backlog > 0 and current_backlog > prev_backlog:
            pct = _safe_pct_change(current_backlog, prev_backlog)
            if pct is not None and pct > 10:
                insights.append({
                    "id": "growing_backlog",
                    "title": "Maintenance backlog is growing",
                    "explanation": (
                        f"Outstanding requests increased from {prev_backlog} to "
                        f"{current_backlog} ({pct:+.1f}%) compared with the previous "
                        f"equivalent period."
                    ),
                    "severity": "warning" if pct > 25 else "info",
                    "metric": current_backlog,
                    "previous_metric": prev_backlog,
                    "percentage_change": pct,
                    "rule": "Backlog count increased >10% vs previous equivalent period",
                    "timestamp": now.isoformat(),
                    "link_filter": "status=OPEN&status=ASSIGNED&status=IN_PROGRESS&status=ON_HOLD",
                })

    # ── Rule 2: Deteriorating resolution time ──
    if prev_start and prev_end:
        current_res = resolution_times(database, organization_id, effective_start, effective_end, scope=scope)
        prev_res = resolution_times(database, organization_id, prev_start, prev_end, scope=scope)

        if (
            current_res["average_hours"] is not None
            and prev_res["average_hours"] is not None
            and current_res["count"] >= 3
            and prev_res["count"] >= 3
        ):
            pct = _safe_pct_change(current_res["average_hours"], prev_res["average_hours"])
            if pct is not None and pct > 15:
                insights.append({
                    "id": "deteriorating_resolution",
                    "title": "Resolution time is increasing",
                    "explanation": (
                        f"Average resolution time increased from "
                        f"{prev_res['average_hours']:.1f}h to "
                        f"{current_res['average_hours']:.1f}h ({pct:+.1f}%)."
                    ),
                    "severity": "warning",
                    "metric": current_res["average_hours"],
                    "previous_metric": prev_res["average_hours"],
                    "percentage_change": pct,
                    "rule": "Average resolution time increased >15% with ≥3 completed requests in each period",
                    "timestamp": now.isoformat(),
                    "link_filter": "status=COMPLETED",
                })

    # ── Rule 3: Repeated categories ──
    categories = maintenance_by_category(database, organization_id, effective_start, effective_end, scope=scope)
    total_in_period = sum(c["count"] for c in categories)
    for cat_info in categories[:3]:
        if total_in_period >= 5 and cat_info["count"] >= 3:
            share = cat_info["count"] / total_in_period * 100
            if share >= 40:
                insights.append({
                    "id": f"recurring_category_{cat_info['category']}",
                    "title": f"High concentration in \"{cat_info['category']}\"",
                    "explanation": (
                        f"\"{cat_info['category']}\" accounts for {cat_info['count']} of "
                        f"{total_in_period} requests ({share:.0f}%) in this period."
                    ),
                    "severity": "info",
                    "metric": cat_info["count"],
                    "rule": "Single category ≥40% of total requests with ≥5 total and ≥3 in category",
                    "timestamp": now.isoformat(),
                    "link_filter": f"category={cat_info['category']}",
                })

    # ── Rule 4: Workload imbalance ──
    workload = staff_workload(database, organization_id, effective_start, effective_end, scope=scope)
    if len(workload) >= 2:
        active_counts = [w["active_assignments"] for w in workload]
        max_active = max(active_counts)
        min_active = min(active_counts)
        if max_active >= 3 and min_active == 0:
            max_staff = next(w for w in workload if w["active_assignments"] == max_active)
            insights.append({
                "id": "workload_imbalance",
                "title": "Possible workload imbalance",
                "explanation": (
                    f"{max_staff['staff_name']} has {max_active} active assignments "
                    f"while at least one staff member has none. Different tasks may "
                    f"require different effort levels."
                ),
                "severity": "info",
                "metric": max_active,
                "rule": "At least one staff member has ≥3 active assignments while another has 0",
                "timestamp": now.isoformat(),
                "link_filter": None,
            })

    # ── Rule 5: High-priority unresolved ──
    urgent_open = _count(
        database,
        select(func.count(MaintenanceRequest.id)).where(
            MaintenanceRequest.organization_id == organization_id,
            MaintenanceRequest.priority.in_([Priority.HIGH, Priority.URGENT]),
            MaintenanceRequest.status.in_(list(_BACKLOG)),
            scope.request_condition(organization_id) if scope is not None else true(),
        ),
    )
    if urgent_open >= 2:
        insights.append({
            "id": "high_priority_unresolved",
            "title": f"{urgent_open} high/urgent requests unresolved",
            "explanation": (
                f"There are {urgent_open} open high-priority or urgent maintenance "
                f"requests that have not been completed or cancelled."
            ),
            "severity": "warning" if urgent_open >= 5 else "info",
            "metric": urgent_open,
            "rule": "≥2 HIGH or URGENT priority requests in non-terminal status",
            "timestamp": now.isoformat(),
            "link_filter": "priority=HIGH&priority=URGENT&status=OPEN&status=ASSIGNED&status=IN_PROGRESS&status=ON_HOLD",
        })

    return insights


# ────────────────────────────────────────────────────────────
# Platform Admin Analytics
# ────────────────────────────────────────────────────────────

def platform_analytics(
    database: Session,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """Platform-wide analytics for Platform Admins."""
    org_total = _count(database, select(func.count(Organization.id)))
    org_active = _count(
        database,
        select(func.count(Organization.id)).where(Organization.is_active.is_(True)),
    )

    user_total = _count(database, select(func.count(User.id)))
    user_active = _count(
        database, select(func.count(User.id)).where(User.is_active.is_(True))
    )

    memberships_by_role = {}
    for role in MembershipRole:
        memberships_by_role[role.value] = _count(
            database,
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.role == role,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            ),
        )

    # Maintenance across all orgs
    maint_conds = []
    if start:
        maint_conds.append(MaintenanceRequest.created_at >= start)
    if end:
        maint_conds.append(MaintenanceRequest.created_at < end)

    total_requests = _count(
        database,
        select(func.count(MaintenanceRequest.id)).where(*maint_conds),
    )
    completed_requests = _count(
        database,
        select(func.count(MaintenanceRequest.id)).where(
            *maint_conds,
            MaintenanceRequest.status == RequestStatus.COMPLETED,
        ),
    )
    backlog_requests = _count(
        database,
        select(func.count(MaintenanceRequest.id)).where(
            MaintenanceRequest.status.in_(list(_BACKLOG)),
        ),
    )

    comparison = None
    prev_start, prev_end = _previous_period(start, end)
    if prev_start and prev_end:
        prev_conds = [
            MaintenanceRequest.created_at >= prev_start,
            MaintenanceRequest.created_at < prev_end,
        ]
        prev_total = _count(
            database, select(func.count(MaintenanceRequest.id)).where(*prev_conds)
        )
        prev_completed = _count(
            database,
            select(func.count(MaintenanceRequest.id)).where(
                *prev_conds, MaintenanceRequest.status == RequestStatus.COMPLETED
            ),
        )
        comparison = {
            "current_period": {"start": start, "end": end},
            "previous_period": {"start": prev_start, "end": prev_end},
            "total_requests": {
                "current": total_requests,
                "previous": prev_total,
                "absolute": total_requests - prev_total,
                "percentage": _safe_pct_change(total_requests, prev_total),
            },
            "completed_requests": {
                "current": completed_requests,
                "previous": prev_completed,
                "absolute": completed_requests - prev_completed,
                "percentage": _safe_pct_change(completed_requests, prev_completed),
            },
        }

    # Per-org summary
    org_rows = database.execute(
        select(
            Organization.id,
            Organization.name,
            Organization.organization_type,
            Organization.is_active,
            func.count(MaintenanceRequest.id).label("request_count"),
        )
        .outerjoin(
            MaintenanceRequest,
            and_(
                MaintenanceRequest.organization_id == Organization.id,
                *maint_conds,
            ),
        )
        .group_by(Organization.id, Organization.name, Organization.organization_type, Organization.is_active)
        .order_by(func.count(MaintenanceRequest.id).desc())
    ).all()

    org_summaries = []
    for org_id, name, otype, is_active, req_count in org_rows:
        member_count = _count(
            database,
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            ),
        )
        room_count = _count(
            database,
            select(func.count(Room.id)).where(Room.organization_id == org_id),
        )
        org_completed = _count(
            database,
            select(func.count(MaintenanceRequest.id)).where(
                MaintenanceRequest.organization_id == org_id,
                MaintenanceRequest.status == RequestStatus.COMPLETED,
                *maint_conds,
            ),
        )
        org_summaries.append({
            "organization_id": org_id,
            "name": name,
            "organization_type": str(otype),
            "is_active": is_active,
            "member_count": member_count,
            "room_count": room_count,
            "request_count": req_count,
            "completed_count": org_completed,
            "completion_rate": round(org_completed / req_count * 100, 1) if req_count > 0 else None,
        })

    # Org creation trend (by month)
    onboarding_trend = database.execute(
        select(
            func.strftime("%Y-%m", Organization.created_at).label("month"),
            func.count(Organization.id),
        )
        .group_by(func.strftime("%Y-%m", Organization.created_at))
        .order_by(func.strftime("%Y-%m", Organization.created_at))
    ).all()

    return {
        "organizations": {
            "total": org_total,
            "active": org_active,
            "suspended": org_total - org_active,
        },
        "users": {
            "total": user_total,
            "active": user_active,
            "suspended": user_total - user_active,
        },
        "memberships_by_role": memberships_by_role,
        "maintenance": {
            "total_requests": total_requests,
            "completed_requests": completed_requests,
            "backlog": backlog_requests,
            "completion_rate": round(completed_requests / total_requests * 100, 1) if total_requests > 0 else None,
        },
        "organization_summaries": org_summaries,
        "comparison": comparison,
        "onboarding_trend": [{"month": m, "count": c} for m, c in onboarding_trend],
    }


# ────────────────────────────────────────────────────────────
# Organization Analytics (Manager View)
# ────────────────────────────────────────────────────────────

def organization_analytics(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    **filters,
) -> dict[str, Any]:
    """Full analytics payload for an organization."""
    counts = maintenance_counts(database, organization_id, start, end, **filters)
    by_priority = maintenance_by_priority(database, organization_id, start, end, **filters)
    by_category = maintenance_by_category(database, organization_id, start, end, **filters)
    comp_rate = completion_rate(database, organization_id, start, end, **filters)
    res_times = resolution_times(database, organization_id, start, end, **filters)
    volume = volume_over_time(database, organization_id, start, end, **filters)
    comparison = period_comparison(database, organization_id, start, end, **filters)
    scope = filters.get("scope")
    workload = staff_workload(database, organization_id, start, end, scope=scope)
    spaces = space_analytics(database, organization_id, scope=scope)
    insights = generate_insights(database, organization_id, start, end, scope=scope)

    return {
        "period": {"start": start, "end": end},
        "summary": counts,
        "by_priority": by_priority,
        "by_category": by_category,
        "completion_rate": comp_rate,
        "resolution_times": res_times,
        "volume_over_time": volume,
        "comparison": comparison,
        "staff_workload": workload,
        "spaces": spaces,
        "insights": insights,
    }


# ────────────────────────────────────────────────────────────
# Resident Personal Stats
# ────────────────────────────────────────────────────────────

def resident_history(
    database: Session,
    organization_id: int,
    user_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """Personal service history for a resident."""
    counts = maintenance_counts(database, organization_id, start, end, created_by=user_id)
    volume = volume_over_time(database, organization_id, start, end, created_by=user_id)
    res_times_data = resolution_times(database, organization_id, start, end, created_by=user_id)

    return {
        "period": {"start": start, "end": end},
        "summary": counts,
        "volume_over_time": volume,
        "resolution_times": res_times_data,
    }


# ────────────────────────────────────────────────────────────
# CSV Export
# ────────────────────────────────────────────────────────────

def export_maintenance_csv(
    database: Session,
    organization_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
    *,
    created_by: int | None = None,
    staff_membership_id: int | None = None,
    category: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    room_id: int | None = None,
    scope=None,
) -> str:
    """Generate CSV string from filtered maintenance requests."""
    conds = _base_conditions(
        organization_id, start, end,
        category=category, priority=priority, status=status,
        room_id=room_id, staff_membership_id=staff_membership_id,
        created_by=created_by, scope=scope,
    )

    rows = database.execute(
        select(
            MaintenanceRequest.id,
            MaintenanceRequest.title,
            MaintenanceRequest.category,
            MaintenanceRequest.priority,
            MaintenanceRequest.status,
            MaintenanceRequest.created_at,
            MaintenanceRequest.completed_at,
            func.coalesce(
                User.full_name, MaintenanceRequest.reporter_name + " (via QR)"
            ).label("creator_name"),
            Room.name.label("room_name"),
        )
        .outerjoin(User, User.id == MaintenanceRequest.created_by)
        .outerjoin(
            Room,
            and_(
                Room.id == MaintenanceRequest.room_id,
                Room.organization_id == MaintenanceRequest.organization_id,
            ),
        )
        .where(*conds)
        .order_by(MaintenanceRequest.created_at.desc())
        .limit(5000)
    ).all()

    lines = ["ID,Title,Category,Priority,Status,Created,Completed,Creator,Room"]
    for row in rows:
        res_id, title, cat, pri, stat, created, completed, creator, room = row
        fields = [
            str(res_id),
            _sanitize_csv_value(title or ""),
            _sanitize_csv_value(cat or ""),
            str(pri),
            str(stat),
            str(created) if created else "",
            str(completed) if completed else "",
            _sanitize_csv_value(creator or ""),
            _sanitize_csv_value(room or ""),
        ]
        # Escape fields with commas, quotes, or newlines
        escaped = []
        for f in fields:
            if "," in f or '"' in f or "\n" in f or "\r" in f:
                escaped.append('"' + f.replace('"', '""') + '"')
            else:
                escaped.append(f)
        lines.append(",".join(escaped))

    return "\r\n".join(lines) + "\r\n"
