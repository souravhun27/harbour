"""Organization Admin Control Centre Service.
Provides organization-wide monitoring, people management, manager/staff oversight,
building/room histories, and repair-time analytics.
"""
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.enums import (
    AssignmentStatus,
    BookingStatus,
    InvitationStatus,
    MembershipRole,
    MembershipStatus,
    Priority,
    RequestStatus,
)
from app.db.models import (
    AuditLog,
    Block,
    Building,
    Floor,
    MaintenanceAssignment,
    MaintenanceIssue,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    Room,
    RoomBooking,
    User,
    WorkNote,
)

PRIORITY_TARGET_HOURS = {
    Priority.URGENT: 4,
    Priority.HIGH: 24,
    Priority.MEDIUM: 48,
    Priority.LOW: 72,
}


def _now() -> datetime:
    return datetime.now(UTC)


def calculate_repair_metrics(request: MaintenanceRequest) -> dict[str, Any]:
    """Calculates high-precision timestamps, active repair duration, and resolution time."""
    reported_at = request.created_at
    resolved_at = request.completed_at

    # Check status history and assignments
    history = request.status_history or []
    assignments = request.assignments or []

    acknowledged_at = None
    assigned_at = None
    work_started_at = None

    for h in history:
        if acknowledged_at is None and h.new_status in (
            RequestStatus.ASSIGNED,
            RequestStatus.IN_PROGRESS,
            RequestStatus.ON_HOLD,
            RequestStatus.COMPLETED,
        ):
            acknowledged_at = h.created_at
        if work_started_at is None and h.new_status == RequestStatus.IN_PROGRESS:
            work_started_at = h.created_at
        if resolved_at is None and h.new_status == RequestStatus.COMPLETED:
            resolved_at = h.created_at

    for a in assignments:
        if assigned_at is None or a.assigned_at < assigned_at:
            assigned_at = a.assigned_at
        if a.accepted_at is not None:
            if work_started_at is None or a.accepted_at < work_started_at:
                work_started_at = a.accepted_at

    if assigned_at and acknowledged_at is None:
        acknowledged_at = assigned_at
    if work_started_at and assigned_at is None:
        assigned_at = work_started_at
    if work_started_at and acknowledged_at is None:
        acknowledged_at = work_started_at

    # Calculate intervals in seconds
    ack_sec = (acknowledged_at - reported_at).total_seconds() if acknowledged_at and reported_at else None
    assign_sec = (assigned_at - reported_at).total_seconds() if assigned_at and reported_at else None
    wait_sec = (work_started_at - assigned_at).total_seconds() if work_started_at and assigned_at else None

    # Active repair duration (actual time spent repairing: work started to resolved)
    active_repair_sec = None
    if resolved_at and work_started_at:
        active_repair_sec = max(0, (resolved_at - work_started_at).total_seconds())

    # Total resolution time (reported to resolved)
    total_resolution_sec = None
    if resolved_at and reported_at:
        total_resolution_sec = max(0, (resolved_at - reported_at).total_seconds())

    target_hours = PRIORITY_TARGET_HOURS.get(request.priority, 48)
    target_seconds = target_hours * 3600

    now = _now()
    if resolved_at:
        effective_duration = total_resolution_sec or 0
        is_overdue = effective_duration > target_seconds
        overdue_sec = max(0, effective_duration - target_seconds) if is_overdue else 0
    elif request.status in (RequestStatus.OPEN, RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD):
        elapsed = (now - reported_at).total_seconds() if reported_at else 0
        is_overdue = elapsed > target_seconds
        overdue_sec = max(0, elapsed - target_seconds) if is_overdue else 0
    else:
        is_overdue = False
        overdue_sec = 0

    return {
        "reported_at": reported_at,
        "acknowledged_at": acknowledged_at,
        "assigned_at": assigned_at,
        "work_started_at": work_started_at,
        "resolved_at": resolved_at,
        "time_to_acknowledge_seconds": max(0, ack_sec) if ack_sec is not None else None,
        "time_to_assign_seconds": max(0, assign_sec) if assign_sec is not None else None,
        "waiting_time_seconds": max(0, wait_sec) if wait_sec is not None else None,
        "active_repair_duration_seconds": active_repair_sec,
        "total_resolution_time_seconds": total_resolution_sec,
        "is_overdue": is_overdue,
        "overdue_duration_seconds": overdue_sec,
        "target_hours": target_hours,
    }


def get_organization_overview(database: Session, organization_id: int) -> dict[str, Any]:
    """Summary overview for the Organization Admin Control Centre."""
    now = _now()

    # Structural metrics
    b_count = database.scalar(select(func.count(Building.id)).where(Building.organization_id == organization_id)) or 0
    blk_count = database.scalar(select(func.count(Block.id)).where(Block.organization_id == organization_id)) or 0
    flr_count = database.scalar(select(func.count(Floor.id)).where(Floor.organization_id == organization_id)) or 0
    room_count = database.scalar(select(func.count(Room.id)).where(Room.organization_id == organization_id)) or 0

    # Member role counts
    member_rows = database.execute(
        select(OrganizationMembership.role, OrganizationMembership.status, func.count(OrganizationMembership.id))
        .where(OrganizationMembership.organization_id == organization_id)
        .group_by(OrganizationMembership.role, OrganizationMembership.status)
    ).all()

    admins_count = 0
    managers_count = 0
    staff_count = 0
    residents_count = 0
    active_members_count = 0

    for role, status, count in member_rows:
        if status == MembershipStatus.ACTIVE:
            active_members_count += count
            if role in (MembershipRole.ORGANIZATION_ADMIN, MembershipRole.OWNER):
                admins_count += count
            elif role == MembershipRole.MANAGER:
                managers_count += count
            elif role == MembershipRole.STAFF:
                staff_count += count
            elif role == MembershipRole.RESIDENT:
                residents_count += count

    pending_invites = database.scalar(
        select(func.count(OrganizationInvitation.id)).where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > now,
        )
    ) or 0

    # Complaints / Maintenance status counts
    req_rows = database.execute(
        select(MaintenanceRequest.status, func.count(MaintenanceRequest.id))
        .where(MaintenanceRequest.organization_id == organization_id)
        .group_by(MaintenanceRequest.status)
    ).all()

    req_counts = {r_status: count for r_status, count in req_rows}
    open_c = req_counts.get(RequestStatus.OPEN, 0)
    in_prog_c = (
        req_counts.get(RequestStatus.ASSIGNED, 0)
        + req_counts.get(RequestStatus.IN_PROGRESS, 0)
        + req_counts.get(RequestStatus.ON_HOLD, 0)
    )
    resolved_c = req_counts.get(RequestStatus.COMPLETED, 0)

    # Check overdue complaints
    active_requests = database.scalars(
        select(MaintenanceRequest)
        .options(
            selectinload(MaintenanceRequest.status_history),
            selectinload(MaintenanceRequest.assignments),
        )
        .where(
            MaintenanceRequest.organization_id == organization_id,
            MaintenanceRequest.status.in_([
                RequestStatus.OPEN,
                RequestStatus.ASSIGNED,
                RequestStatus.IN_PROGRESS,
                RequestStatus.ON_HOLD,
            ]),
        )
    ).all()

    overdue_c = 0
    for req in active_requests:
        metrics = calculate_repair_metrics(req)
        if metrics["is_overdue"]:
            overdue_c += 1

    bookings_c = database.scalar(
        select(func.count(RoomBooking.id)).where(RoomBooking.organization_id == organization_id)
    ) or 0
    booking_counts = dict(
        database.execute(
            select(RoomBooking.status, func.count(RoomBooking.id))
            .where(RoomBooking.organization_id == organization_id)
            .group_by(RoomBooking.status)
        ).all()
    )

    # Recent organizational activity from AuditLog
    recent_logs = database.scalars(
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(10)
    ).all()

    activity_items = [
        {
            "id": log.id,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "actor_name": log.actor.full_name if log.actor else "System",
            "created_at": log.created_at.isoformat() if hasattr(log.created_at, "isoformat") else str(log.created_at),
            "details": log.details,
            "summary": f"{log.action} {log.entity_type} #{log.entity_id}" if log.entity_id else f"{log.action} {log.entity_type}",
        }
        for log in recent_logs
    ]

    org = database.get(Organization, organization_id)
    org_dict = {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "organization_type": org.organization_type.value if hasattr(org.organization_type, "value") else str(org.organization_type),
        "is_active": org.is_active,
        "description": org.settings.get("description") if isinstance(org.settings, dict) else None,
        "address": org.settings.get("address") if isinstance(org.settings, dict) else None,
        "contact_email": org.settings.get("contact_email") if isinstance(org.settings, dict) else None,
        "contact_phone": org.settings.get("contact_phone") if isinstance(org.settings, dict) else None,
    } if org else {
        "id": organization_id,
        "name": "Organization",
        "slug": "",
        "organization_type": "other",
        "is_active": True,
        "description": None,
        "address": None,
        "contact_email": None,
        "contact_phone": None,
    }

    counts_dict = {
        "buildings": b_count,
        "blocks": blk_count,
        "floors": flr_count,
        "rooms": room_count,
        "org_admins": admins_count,
        "managers": managers_count,
        "staff": staff_count,
        "residents": residents_count,
        "total_active_members": active_members_count,
        "pending_invitations": pending_invites,
    }

    complaint_counts_dict = {
        "open": open_c,
        "in_progress": in_prog_c,
        "on_hold": req_counts.get(RequestStatus.ON_HOLD, 0),
        "completed": resolved_c,
        "cancelled": req_counts.get(RequestStatus.CANCELLED, 0),
        "total": sum(req_counts.values()),
        "overdue": overdue_c,
    }

    bookings_dict = {
        "total": bookings_c,
        "pending": booking_counts.get(BookingStatus.PENDING, 0),
        "confirmed": booking_counts.get(BookingStatus.CONFIRMED, 0),
    }

    return {
        "organization": org_dict,
        "counts": counts_dict,
        "complaint_counts": complaint_counts_dict,
        "bookings": bookings_dict,
        "recent_activity": activity_items,
        # Flat keys for backward compatibility
        "buildings": b_count,
        "blocks": blk_count,
        "floors": flr_count,
        "rooms": room_count,
        "organization_admins": admins_count,
        "managers": managers_count,
        "staff": staff_count,
        "residents": residents_count,
        "active_members": active_members_count,
        "pending_invitations": pending_invites,
        "open_complaints": open_c,
        "in_progress_complaints": in_prog_c,
        "resolved_complaints": resolved_c,
        "overdue_complaints": overdue_c,
        "total_bookings": bookings_c,
    }


def list_members(
    database: Session,
    organization_id: int,
    *,
    role: str | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Member directory with role/status filters."""
    conditions = [OrganizationMembership.organization_id == organization_id]
    if role and role.strip() and role != "ALL":
        conditions.append(OrganizationMembership.role == MembershipRole(role))
    if status and status.strip() and status != "ALL":
        conditions.append(OrganizationMembership.status == MembershipStatus(status))
    if query and query.strip():
        like = f"%{query.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(User.full_name).like(like),
                func.lower(User.email).like(like),
            )
        )

    stmt = (
        select(OrganizationMembership)
        .join(User, User.id == OrganizationMembership.user_id)
        .options(selectinload(OrganizationMembership.user))
        .where(*conditions)
    )

    total = database.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    memberships = database.scalars(
        stmt.order_by(OrganizationMembership.status, OrganizationMembership.role, User.full_name)
        .offset(offset)
        .limit(limit)
    ).all()

    from app.core.positions import position_for, template_for

    organization = database.get(Organization, organization_id)
    template = template_for(organization)
    items = []
    for m in memberships:
        # Find latest activity
        last_action = database.scalar(
            select(AuditLog.created_at)
            .where(AuditLog.organization_id == organization_id, AuditLog.actor_user_id == m.user_id)
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
        items.append({
            "membership_id": m.id,
            "user_id": m.user_id,
            "full_name": m.user.full_name,
            "email": m.user.email,
            "role": m.role.value,
            "position_label": position_for(template, m.role, m.position_key).label,
            "status": m.status.value,
            "created_at": m.created_at,
            "last_activity": last_action or m.updated_at,
        })

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_manager_oversight(database: Session, organization_id: int) -> list[dict[str, Any]]:
    """Detailed manager monitoring: assigned workload and status."""
    managers = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == MembershipRole.MANAGER,
        )
        .order_by(OrganizationMembership.status, OrganizationMembership.user_id)
    ).all()

    result = []
    for m in managers:
        # Count tasks assigned by this manager
        assigned_tasks = database.scalars(
            select(MaintenanceAssignment)
            .options(selectinload(MaintenanceAssignment.request))
            .where(
                MaintenanceAssignment.organization_id == organization_id,
                MaintenanceAssignment.assigned_by_user_id == m.user_id,
            )
        ).all()

        open_tasks = 0
        in_progress_tasks = 0
        completed_tasks = 0
        overdue_tasks = 0

        for a in assigned_tasks:
            req = a.request
            if not req:
                continue
            if req.status == RequestStatus.COMPLETED:
                completed_tasks += 1
            elif req.status == RequestStatus.OPEN:
                open_tasks += 1
            elif req.status in (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD):
                in_progress_tasks += 1
                metrics = calculate_repair_metrics(req)
                if metrics["is_overdue"]:
                    overdue_tasks += 1

        last_activity = database.scalar(
            select(AuditLog.created_at)
            .where(AuditLog.organization_id == organization_id, AuditLog.actor_user_id == m.user_id)
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )

        result.append({
            "user_id": m.user_id,
            "full_name": m.user.full_name,
            "email": m.user.email,
            "status": m.status.value,
            "assigned_areas": "All buildings & shared facilities",
            "open_tasks": open_tasks,
            "in_progress_tasks": in_progress_tasks,
            "completed_tasks": completed_tasks,
            "overdue_tasks": overdue_tasks,
            "total_assigned": len(assigned_tasks),
            "last_activity": last_activity or m.updated_at,
        })
    return result


def get_staff_monitoring(database: Session, organization_id: int) -> list[dict[str, Any]]:
    """Staff workload and active tasks monitoring."""
    staff_members = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role == MembershipRole.STAFF,
        )
        .order_by(OrganizationMembership.status, OrganizationMembership.user_id)
    ).all()

    result = []
    for s in staff_members:
        assignments = database.scalars(
            select(MaintenanceAssignment)
            .options(
                selectinload(MaintenanceAssignment.request).selectinload(MaintenanceRequest.room).selectinload(Room.building),
                selectinload(MaintenanceAssignment.request).selectinload(MaintenanceRequest.status_history),
                selectinload(MaintenanceAssignment.request).selectinload(MaintenanceRequest.assignments),
            )
            .where(
                MaintenanceAssignment.organization_id == organization_id,
                MaintenanceAssignment.assigned_staff_membership_id == s.id,
            )
            .order_by(MaintenanceAssignment.assigned_at.desc())
        ).all()

        current_tasks = []
        completed_count = 0
        open_assigned_count = 0
        in_progress_count = 0
        overdue_count = 0

        for a in assignments:
            req = a.request
            if not req:
                continue
            metrics = calculate_repair_metrics(req)
            if req.status == RequestStatus.COMPLETED:
                completed_count += 1
            else:
                if req.status == RequestStatus.ASSIGNED:
                    open_assigned_count += 1
                elif req.status in (RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD):
                    in_progress_count += 1
                if metrics["is_overdue"]:
                    overdue_count += 1

                b_name = req.room.building.name if (req.room and req.room.building) else "Main Property"
                r_name = req.room.name if req.room else "General Area"

                current_tasks.append({
                    "task_id": req.id,
                    "title": req.title,
                    "category": req.category,
                    "priority": req.priority.value,
                    "status": req.status.value,
                    "building_name": b_name,
                    "room_name": r_name,
                    "assigned_at": a.assigned_at,
                    "work_started_at": a.accepted_at or metrics["work_started_at"],
                    "is_overdue": metrics["is_overdue"],
                })

        result.append({
            "membership_id": s.id,
            "user_id": s.user_id,
            "full_name": s.user.full_name,
            "email": s.user.email,
            "status": s.status.value,
            "current_tasks": current_tasks,
            "open_assigned_count": open_assigned_count,
            "in_progress_count": in_progress_count,
            "completed_count": completed_count,
            "overdue_count": overdue_count,
        })
    return result


def get_building_hierarchy_with_stats(database: Session, organization_id: int) -> list[dict[str, Any]]:
    """Complete building structure with maintenance history summaries."""
    buildings = database.scalars(
        select(Building)
        .options(
            selectinload(Building.blocks),
            selectinload(Building.floors),
            selectinload(Building.rooms),
        )
        .where(Building.organization_id == organization_id)
        .order_by(Building.name)
    ).all()

    result = []
    for b in buildings:
        room_ids = [r.id for r in b.rooms]
        total_reqs = 0
        open_issues = 0
        in_prog_issues = 0
        resolved_issues = 0

        if room_ids:
            reqs = database.scalars(
                select(MaintenanceRequest)
                .where(
                    MaintenanceRequest.organization_id == organization_id,
                    MaintenanceRequest.room_id.in_(room_ids),
                )
            ).all()
            total_reqs = len(reqs)
            for req in reqs:
                if req.status == RequestStatus.COMPLETED:
                    resolved_issues += 1
                elif req.status == RequestStatus.OPEN:
                    open_issues += 1
                elif req.status in (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD):
                    in_prog_issues += 1

        per_room: dict[int, int] = {}
        if room_ids:
            for req in reqs:
                per_room[req.room_id] = per_room.get(req.room_id, 0) + 1

        rooms_data = [
            {
                "id": r.id,
                "name": r.name,
                "unit_number": r.name,
                "room_type": r.room_type.value,
                "capacity": r.capacity,
                "block_id": r.block_id,
                "floor_id": r.floor_id,
                "complaints_count": per_room.get(r.id, 0),
            }
            for r in sorted(b.rooms, key=lambda room: room.name)
        ]

        # Nested tree for the control centre: building -> blocks -> floors -> rooms.
        # Floors/rooms without a block, and rooms without a floor, are grouped
        # under "Unassigned" entries so nothing disappears from the tree.
        def floor_view(floor_id, floor_number, label, rooms):
            return {"id": floor_id, "floor_number": floor_number, "name": label, "rooms": rooms}

        block_views = []
        block_ids = [blk.id for blk in sorted(b.blocks, key=lambda blk: blk.name)]
        for block_id in [*block_ids, None]:
            block = next((blk for blk in b.blocks if blk.id == block_id), None)
            floors = sorted(
                (fl for fl in b.floors if fl.block_id == block_id),
                key=lambda fl: fl.floor_number,
            )
            floor_views = [
                floor_view(
                    fl.id,
                    fl.floor_number,
                    fl.floor_label,
                    [room for room in rooms_data if room["floor_id"] == fl.id],
                )
                for fl in floors
            ]
            loose = [
                room
                for room in rooms_data
                if room["floor_id"] is None and room["block_id"] == block_id
            ]
            if loose:
                floor_views.append(floor_view(None, None, "No floor assigned", loose))
            if block is None and not floor_views:
                continue
            block_views.append(
                {
                    "id": block.id if block else None,
                    "name": block.name if block else "Unassigned",
                    "floors": floor_views,
                }
            )

        result.append({
            "id": b.id,
            "name": b.name,
            "code": b.code,
            "address": b.address,
            "description": b.description,
            "is_active": b.is_active,
            "blocks_count": len(b.blocks),
            "floors_count": len(b.floors),
            "rooms_count": len(b.rooms),
            "total_complaints": total_reqs,
            "complaints_count": total_reqs,
            "blocks": block_views,
            "open_issues": open_issues,
            "in_progress_issues": in_prog_issues,
            "resolved_issues": resolved_issues,
            "rooms": rooms_data,
        })
    return result


def _floor_label(floor: Any) -> str | None:
    if floor is None:
        return None
    label = getattr(floor, "floor_label", None)
    return f"Floor {floor.floor_number}" + (f" ({label})" if label else "")


def get_room_detailed_history(database: Session, organization_id: int, room_id: int) -> dict[str, Any]:
    """Detailed maintenance and repair history for a room."""
    room = database.scalar(
        select(Room)
        .options(
            selectinload(Room.building),
            selectinload(Room.block),
            selectinload(Room.floor),
        )
        .where(Room.id == room_id, Room.organization_id == organization_id)
    )
    if not room:
        return {}

    requests = database.scalars(
        select(MaintenanceRequest)
        .options(
            selectinload(MaintenanceRequest.creator),
            selectinload(MaintenanceRequest.assignments).selectinload(MaintenanceAssignment.staff_membership).selectinload(OrganizationMembership.user),
            selectinload(MaintenanceRequest.status_history),
            selectinload(MaintenanceRequest.work_notes),
            selectinload(MaintenanceRequest.issues),
        )
        .where(
            MaintenanceRequest.organization_id == organization_id,
            MaintenanceRequest.room_id == room_id,
        )
        .order_by(MaintenanceRequest.created_at.desc())
    ).all()

    # Track categories for recurring detection
    category_counts: dict[str, int] = {}
    complaint_list = []

    for req in requests:
        category_counts[req.category] = category_counts.get(req.category, 0) + 1
        metrics = calculate_repair_metrics(req)

        assigned_staff_name = None
        for a in req.assignments:
            if a.staff_membership and a.staff_membership.user:
                assigned_staff_name = a.staff_membership.user.full_name
                break

        complaint_list.append({
            "id": req.id,
            "title": req.title,
            "description": req.description,
            "category": req.category,
            "priority": req.priority.value,
            "status": req.status.value,
            "created_at": req.created_at,
            "completed_at": req.completed_at,
            "reporter_name": req.creator.full_name if req.creator else (req.reporter_name or "Unknown"),
            "assigned_staff": assigned_staff_name or "Unassigned",
            "staff_name": assigned_staff_name or "Unassigned",
            "total_resolution_time_seconds": (metrics or {}).get("total_resolution_time_seconds"),
            "metrics": metrics,
            "notes_count": len(req.work_notes),
            "issues_count": len(req.issues),
        })

    recurring_categories = [cat for cat, cnt in category_counts.items() if cnt > 1]

    return {
        "room_id": room.id,
        "name": room.name,
        "room_type": room.room_type.value,
        "capacity": room.capacity,
        "building_name": room.building.name if room.building else "General Property",
        "block_name": room.block.name if room.block else None,
        "floor_name": _floor_label(room.floor),
        "total_complaints": len(requests),
        "complaints_count": len(requests),
        "recurring_issue_flag": bool(recurring_categories),
        "room": {
            "id": room.id,
            "unit_number": room.name,
            "room_type": room.room_type.value,
            "building": room.building.name if room.building else "General Property",
            "block": room.block.name if room.block else "No block",
            "floor": _floor_label(room.floor) or "No floor",
            "occupants_count": room.capacity or 0,
        },
        "recurring_categories": recurring_categories,
        "complaints": complaint_list,
    }


def list_complaints_register(
    database: Session,
    organization_id: int,
    *,
    building_id: int | None = None,
    room_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    staff_user_id: int | None = None,
    manager_user_id: int | None = None,
    query: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Organization-wide complaints register with extensive filtering."""
    conditions = [MaintenanceRequest.organization_id == organization_id]

    if building_id:
        conditions.append(Room.building_id == building_id)
    if room_id:
        conditions.append(MaintenanceRequest.room_id == room_id)
    if status and status != "ALL":
        conditions.append(MaintenanceRequest.status == RequestStatus(status))
    if priority and priority != "ALL":
        conditions.append(MaintenanceRequest.priority == Priority(priority))
    if start_date:
        conditions.append(MaintenanceRequest.created_at >= start_date)
    if end_date:
        conditions.append(MaintenanceRequest.created_at <= end_date)
    if query and query.strip():
        like = f"%{query.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(MaintenanceRequest.title).like(like),
                func.lower(MaintenanceRequest.description).like(like),
                func.lower(MaintenanceRequest.category).like(like),
            )
        )

    stmt = (
        select(MaintenanceRequest)
        .outerjoin(Room, Room.id == MaintenanceRequest.room_id)
        .options(
            selectinload(MaintenanceRequest.creator),
            selectinload(MaintenanceRequest.room).selectinload(Room.building),
            selectinload(MaintenanceRequest.room).selectinload(Room.block),
            selectinload(MaintenanceRequest.room).selectinload(Room.floor),
            selectinload(MaintenanceRequest.assignments).selectinload(MaintenanceAssignment.staff_membership).selectinload(OrganizationMembership.user),
            selectinload(MaintenanceRequest.assignments).selectinload(MaintenanceAssignment.assigned_by),
            selectinload(MaintenanceRequest.status_history),
            selectinload(MaintenanceRequest.work_notes).selectinload(WorkNote.author),
            selectinload(MaintenanceRequest.issues),
        )
        .where(*conditions)
    )

    total = database.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    requests = database.scalars(
        stmt.order_by(MaintenanceRequest.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    items = []
    for req in requests:
        metrics = calculate_repair_metrics(req)

        assigned_staff_name = None
        assigned_manager_name = None
        for a in req.assignments:
            if a.staff_membership and a.staff_membership.user and not assigned_staff_name:
                assigned_staff_name = a.staff_membership.user.full_name
            if a.assigned_by and not assigned_manager_name:
                assigned_manager_name = a.assigned_by.full_name

        # History timeline
        timeline = [
            {
                "previous_status": h.previous_status.value if h.previous_status else None,
                "new_status": h.new_status.value,
                "created_at": h.created_at,
                "note": h.note,
            }
            for h in (req.status_history or [])
        ]

        notes = [
            {
                "id": n.id,
                "author_name": n.author.full_name if n.author else "Staff",
                "note": n.note,
                "created_at": n.created_at,
            }
            for n in (req.work_notes or [])
        ]

        b_name = req.room.building.name if (req.room and req.room.building) else "Main Property"
        r_name = req.room.name if req.room else "General Facility"
        blk_name = req.room.block.name if (req.room and req.room.block) else None
        flr_name = _floor_label(req.room.floor) if (req.room and req.room.floor) else None

        items.append({
            "id": req.id,
            "title": req.title,
            "description": req.description,
            "category": req.category,
            "priority": req.priority.value,
            "status": req.status.value,
            "created_at": req.created_at,
            "completed_at": req.completed_at,
            "reporter_name": req.creator.full_name if req.creator else (req.reporter_name or "Anonymous"),
            "reporter_email": req.creator.email if req.creator else (req.reporter_contact or ""),
            "building_name": b_name,
            "block_name": blk_name,
            "floor_name": flr_name,
            "room_name": r_name,
            "assigned_staff": assigned_staff_name or "Unassigned",
            "assigned_manager": assigned_manager_name or "Unassigned",
            "metrics": metrics,
            "timeline": timeline,
            "work_notes": notes,
            "issues_count": len(req.issues),
        })

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_repair_analytics(database: Session, organization_id: int) -> dict[str, Any]:
    """Accurate repair-time tracking and performance analytics."""
    requests = database.scalars(
        select(MaintenanceRequest)
        .options(
            selectinload(MaintenanceRequest.status_history),
            selectinload(MaintenanceRequest.assignments),
        )
        .where(MaintenanceRequest.organization_id == organization_id)
    ).all()

    total_requests = len(requests)
    ack_times = []
    assign_times = []
    wait_times = []
    active_repair_times = []
    total_resolution_times = []

    priority_resolution: dict[str, list[float]] = {p.value: [] for p in Priority}
    recent_cycles = []

    for req in requests:
        m = calculate_repair_metrics(req)
        if m["time_to_acknowledge_seconds"] is not None:
            ack_times.append(m["time_to_acknowledge_seconds"])
        if m["time_to_assign_seconds"] is not None:
            assign_times.append(m["time_to_assign_seconds"])
        if m["waiting_time_seconds"] is not None:
            wait_times.append(m["waiting_time_seconds"])
        if m["active_repair_duration_seconds"] is not None:
            active_repair_times.append(m["active_repair_duration_seconds"])
        if m["total_resolution_time_seconds"] is not None:
            total_resolution_times.append(m["total_resolution_time_seconds"])
            priority_resolution[req.priority.value].append(m["total_resolution_time_seconds"])

        if req.status == RequestStatus.COMPLETED and len(recent_cycles) < 15:
            recent_cycles.append({
                "request_id": req.id,
                "title": req.title,
                "priority": req.priority.value,
                "reported_at": m["reported_at"],
                "acknowledged_at": m["acknowledged_at"],
                "assigned_at": m["assigned_at"],
                "work_started_at": m["work_started_at"],
                "resolved_at": m["resolved_at"],
                "active_repair_duration_hours": round((m["active_repair_duration_seconds"] or 0) / 3600, 2),
                "total_resolution_time_hours": round((m["total_resolution_time_seconds"] or 0) / 3600, 2),
                "was_overdue": m["is_overdue"],
            })

    def _avg(arr: list[float]) -> float:
        return round(sum(arr) / len(arr), 1) if arr else 0.0

    summary_dict = {
        "total_reported": total_requests,
        "total_resolved": len(total_resolution_times),
        "currently_open": len([r for r in requests if r.status in (RequestStatus.OPEN, RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS, RequestStatus.ON_HOLD)]),
        "overdue_count": len([r for r in requests if calculate_repair_metrics(r)["is_overdue"]]),
        "avg_time_to_acknowledge_seconds": _avg(ack_times) if ack_times else None,
        "avg_time_to_assign_seconds": _avg(assign_times) if assign_times else None,
        "avg_waiting_time_seconds": _avg(wait_times) if wait_times else None,
        "avg_active_repair_duration_seconds": _avg(active_repair_times) if active_repair_times else None,
        "avg_total_resolution_time_seconds": _avg(total_resolution_times) if total_resolution_times else None,
    }

    by_priority_dict = {
        p: {
            "count": len(times),
            "avg_active_repair_duration_seconds": None,
            "avg_total_resolution_time_seconds": _avg(times) if times else None,
        }
        for p, times in priority_resolution.items()
    }

    cycles_list = [
        {
            "id": c["request_id"],
            "title": c["title"],
            "priority": c["priority"],
            "reported_at": c["reported_at"].isoformat() if hasattr(c["reported_at"], "isoformat") else str(c["reported_at"]),
            "resolved_at": c["resolved_at"].isoformat() if hasattr(c["resolved_at"], "isoformat") else (str(c["resolved_at"]) if c["resolved_at"] else None),
            "active_repair_duration_seconds": round(c["active_repair_duration_hours"] * 3600),
            "total_resolution_time_seconds": round(c["total_resolution_time_hours"] * 3600),
        }
        for c in recent_cycles
    ]

    return {
        "summary": summary_dict,
        "by_priority": by_priority_dict,
        "recent_cycles": cycles_list,
        # Flat keys for backward compatibility
        "total_analyzed": total_requests,
        "resolved_count": len(total_resolution_times),
        "average_time_to_acknowledge_seconds": _avg(ack_times),
        "average_time_to_assign_seconds": _avg(assign_times),
        "average_waiting_time_seconds": _avg(wait_times),
        "average_active_repair_seconds": _avg(active_repair_times),
        "average_total_resolution_seconds": _avg(total_resolution_times),
        "average_active_repair_hours": round(_avg(active_repair_times) / 3600, 2),
        "average_total_resolution_hours": round(_avg(total_resolution_times) / 3600, 2),
        "priority_resolution_hours": {
            p: round(_avg(times) / 3600, 2) for p, times in priority_resolution.items()
        },
    }


def get_organization_reports(database: Session, organization_id: int) -> dict[str, Any]:
    """Organization-wide historical trends, building reports, and staff workload."""
    now = _now()
    two_weeks_ago = now - timedelta(days=14)
    eight_weeks_ago = now - timedelta(weeks=8)
    one_year_ago = now - timedelta(days=365)

    all_reqs = database.scalars(
        select(MaintenanceRequest)
        .options(
            selectinload(MaintenanceRequest.room).selectinload(Room.building),
            selectinload(MaintenanceRequest.status_history),
            selectinload(MaintenanceRequest.assignments).selectinload(MaintenanceAssignment.staff_membership).selectinload(OrganizationMembership.user),
        )
        .where(MaintenanceRequest.organization_id == organization_id)
        .order_by(MaintenanceRequest.created_at)
    ).all()

    # Daily breakdown (last 14 days)
    daily_map: dict[str, int] = {}
    for i in range(14):
        d = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d] = 0

    # Monthly breakdown (last 12 months)
    monthly_map: dict[str, int] = {}
    for i in range(12):
        m_str = (now - timedelta(days=i * 30)).strftime("%Y-%m")
        monthly_map[m_str] = 0

    # Building reports
    org_buildings = database.scalars(
        select(Building)
        .options(selectinload(Building.rooms))
        .where(Building.organization_id == organization_id)
    ).all()

    building_map: dict[int, dict[str, Any]] = {}
    for b in org_buildings:
        building_map[b.id] = {
            "building_id": b.id,
            "building_name": b.name,
            "total_rooms": len(b.rooms) if b.rooms else 0,
            "complaints_count": 0,
            "open_complaints": 0,
            "resolved_complaints": 0,
            "avg_resolution_seconds": None,
            "total": 0,
            "completed": 0,
            "open": 0,
        }

    # Room recurring issues
    room_map: dict[int, dict[str, Any]] = {}
    # Staff workload
    staff_workload_map: dict[int, dict[str, Any]] = {}

    for req in all_reqs:
        # Daily
        day_str = req.created_at.strftime("%Y-%m-%d")
        if day_str in daily_map:
            daily_map[day_str] += 1

        # Monthly
        month_str = req.created_at.strftime("%Y-%m")
        if month_str in monthly_map:
            monthly_map[month_str] += 1

        # Building
        b_id = req.room.building_id if (req.room and req.room.building_id) else None
        b_entry = building_map.get(b_id) if b_id else None
        if b_entry:
            b_entry["complaints_count"] += 1
            b_entry["total"] += 1
            if req.status == RequestStatus.COMPLETED:
                b_entry["resolved_complaints"] += 1
                b_entry["completed"] += 1
            else:
                b_entry["open_complaints"] += 1
                b_entry["open"] += 1

        # Room recurring
        if req.room:
            r_id = req.room_id
            if r_id not in room_map:
                b_name = req.room.building.name if (req.room and req.room.building) else "Main Property"
                room_map[r_id] = {
                    "room_id": r_id,
                    "unit_number": req.room.name,
                    "building_name": b_name,
                    "complaints_count": 0,
                    "room_name": f"{b_name} - {req.room.name}",
                }
            room_map[r_id]["complaints_count"] += 1

        # Staff
        for a in req.assignments:
            if a.staff_membership and a.staff_membership.user:
                u_id = a.staff_membership.user_id
                s_name = a.staff_membership.user.full_name
                if u_id not in staff_workload_map:
                    staff_workload_map[u_id] = {
                        "user_id": u_id,
                        "staff_name": s_name,
                        "active_tasks": 0,
                        "completed_tasks": 0,
                        "assigned": 0,
                        "completed": 0,
                    }
                if req.status == RequestStatus.COMPLETED:
                    staff_workload_map[u_id]["completed_tasks"] += 1
                    staff_workload_map[u_id]["completed"] += 1
                else:
                    staff_workload_map[u_id]["active_tasks"] += 1
                    staff_workload_map[u_id]["assigned"] += 1

    top_recurring_rooms = sorted(
        list(room_map.values()),
        key=lambda x: x["complaints_count"],
        reverse=True,
    )[:10]

    daily_complaints_14d = [{"date": k, "reported": v, "resolved": 0} for k, v in sorted(daily_map.items())]
    monthly_complaints_12m = [{"month": k, "reported": v, "resolved": 0} for k, v in sorted(monthly_map.items())]

    return {
        "daily_complaints_14d": daily_complaints_14d,
        "monthly_complaints_12m": monthly_complaints_12m,
        "daily_complaints": [{"date": k, "count": v} for k, v in sorted(daily_map.items())],
        "monthly_complaints": [{"month": k, "count": v} for k, v in sorted(monthly_map.items())],
        "building_reports": list(building_map.values()),
        "top_recurring_rooms": top_recurring_rooms,
        "staff_workload": list(staff_workload_map.values()),
    }


def list_activity_timeline(
    database: Session,
    organization_id: int,
    *,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Organization-wide activity timeline."""
    conditions = [AuditLog.organization_id == organization_id]
    if action and action.strip():
        conditions.append(AuditLog.action == action.strip())

    stmt = (
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(*conditions)
        .order_by(AuditLog.created_at.desc())
    )
    total = database.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    logs = database.scalars(stmt.offset(offset).limit(limit)).all()

    items = [
        {
            "id": log.id,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "actor_name": log.actor.full_name if log.actor else "System",
            "actor_email": log.actor.email if log.actor else None,
            "created_at": log.created_at,
            "details": log.details,
        }
        for log in logs
    ]
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }
