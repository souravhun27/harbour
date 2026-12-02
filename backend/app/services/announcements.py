from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.db.enums import MANAGEMENT_ROLES, AnnouncementAudience, AnnouncementStatus, MembershipRole, MembershipStatus
from app.db.models import (
    Announcement,
    MaintenanceRequest,
    Notification,
    Organization,
    OrganizationMembership,
    RoomBooking,
    User,
)
from app.schemas.announcements import AnnouncementCreate, AnnouncementPatch


class AnnouncementNotFound(Exception):
    pass


class AnnouncementForbidden(Exception):
    pass


class AnnouncementConflict(Exception):
    pass


class AnnouncementInvalid(Exception):
    pass


def _membership(
    database: Session, organization_id: int, user: User
) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
        )
    )
    if membership is None:
        raise AnnouncementForbidden
    return membership


def _manager_membership(
    database: Session, organization_id: int, user: User
) -> OrganizationMembership:
    membership = _membership(database, organization_id, user)
    if membership.role not in MANAGEMENT_ROLES:
        raise AnnouncementForbidden
    return membership


def _announcement_query(organization_id: int):
    return (
        select(Announcement)
        .options(selectinload(Announcement.created_by))
        .where(Announcement.organization_id == organization_id)
    )


def _validate_expiry(expires_at: datetime | None) -> None:
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise AnnouncementInvalid("Expiry time must be in the future.")


def _eligible_audiences(role: MembershipRole) -> tuple[str, ...]:
    if role == MembershipRole.RESIDENT:
        return (AnnouncementAudience.ALL.value, AnnouncementAudience.RESIDENTS.value)
    if role == MembershipRole.STAFF:
        return (AnnouncementAudience.ALL.value, AnnouncementAudience.STAFF.value)
    return (AnnouncementAudience.ALL.value, AnnouncementAudience.MANAGERS.value)


def _is_active_recipient(
    database: Session, organization_id: int, user_id: int
) -> bool:
    return (
        database.scalar(
            select(OrganizationMembership.id)
            .join(User, User.id == OrganizationMembership.user_id)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
                User.is_active.is_(True),
                Organization.is_active.is_(True),
            )
        )
        is not None
    )


def _notification_destination(resource_type: str, resource_id: int) -> str:
    destinations = {
        "ANNOUNCEMENT": f"/app/announcements/{resource_id}",
        "MAINTENANCE_REQUEST": "/app",
        "BOOKING": "/app/spaces",
        "CONVERSATION": f"/app/messages/{resource_id}",
        "JOIN_REQUEST": "/app/members",
    }
    destination = destinations.get(resource_type)
    if destination is None or not (
        destination == "/app" or destination.startswith("/app/")
    ):
        raise ValueError("Unsupported internal notification destination")
    return destination


def _add_notification(
    database: Session,
    *,
    organization_id: int,
    recipient_user_id: int,
    notification_type: str,
    title: str,
    message: str,
    event_key: str,
    resource_type: str,
    resource_id: int,
) -> None:
    database.add(
        Notification(
            organization_id=organization_id,
            recipient_user_id=recipient_user_id,
            notification_type=notification_type,
            title=title[:180],
            message=message,
            event_key=event_key,
            resource_type=resource_type,
            resource_id=resource_id,
            destination=_notification_destination(resource_type, resource_id),
        )
    )


def _email_user(database: Session, user_id: int, heading: str, detail: str, path: str) -> None:
    from app.services.email import queue_update_email

    user = database.get(User, user_id)
    if user is not None and user.is_active:
        queue_update_email(database, user.email, heading, detail, path)


def _notify_announcement_recipients(
    database: Session, announcement: Announcement
) -> None:
    roles = {
        AnnouncementAudience.ALL.value: (
            MembershipRole.RESIDENT,
            MembershipRole.STAFF,
            MembershipRole.MANAGER,
            MembershipRole.ORGANIZATION_ADMIN,
            MembershipRole.OWNER,
        ),
        AnnouncementAudience.RESIDENTS.value: (MembershipRole.RESIDENT,),
        AnnouncementAudience.STAFF.value: (MembershipRole.STAFF,),
        AnnouncementAudience.MANAGERS.value: (MembershipRole.MANAGER, MembershipRole.ORGANIZATION_ADMIN, MembershipRole.OWNER),
    }[announcement.audience]
    last_id = 0
    while True:
        recipients = database.execute(
            select(OrganizationMembership.id, OrganizationMembership.user_id)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.organization_id == announcement.organization_id,
                OrganizationMembership.id > last_id,
                OrganizationMembership.role.in_(roles),
                OrganizationMembership.status == MembershipStatus.ACTIVE,
                User.is_active.is_(True),
                User.id != announcement.created_by_user_id,
            )
            .order_by(OrganizationMembership.id)
            .limit(500)
        ).all()
        if not recipients:
            break
        last_id = recipients[-1].id
        for _membership_id, recipient_id in recipients:
            _add_notification(
                database,
                organization_id=announcement.organization_id,
                recipient_user_id=recipient_id,
                notification_type="ANNOUNCEMENT_PUBLISHED",
                title="New announcement",
                message=announcement.title,
                event_key=(
                    f"announcement-published:{announcement.organization_id}:"
                    f"{announcement.id}:{recipient_id}"
                ),
                resource_type="ANNOUNCEMENT",
                resource_id=announcement.id,
            )
        database.flush()


def create_draft(
    database: Session,
    organization_id: int,
    actor: User,
    payload: AnnouncementCreate,
) -> Announcement:
    _manager_membership(database, organization_id, actor)
    _validate_expiry(payload.expires_at)
    announcement = Announcement(
        organization_id=organization_id,
        created_by_user_id=actor.id,
        title=payload.title,
        body=payload.body,
        category=payload.category,
        audience=payload.audience,
        is_pinned=payload.is_pinned,
        expires_at=payload.expires_at,
        status=AnnouncementStatus.DRAFT.value,
    )
    database.add(announcement)
    database.commit()
    return database.scalar(
        _announcement_query(organization_id).where(Announcement.id == announcement.id)
    )


def update_draft(
    database: Session,
    organization_id: int,
    announcement_id: int,
    actor: User,
    payload: AnnouncementPatch,
) -> Announcement:
    _manager_membership(database, organization_id, actor)
    announcement = database.scalar(
        _announcement_query(organization_id).where(
            Announcement.id == announcement_id
        )
    )
    if announcement is None:
        raise AnnouncementNotFound
    if announcement.status != AnnouncementStatus.DRAFT.value:
        raise AnnouncementConflict("Only draft announcements can be edited.")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise AnnouncementInvalid("At least one field must be provided.")
    if "expires_at" in updates:
        _validate_expiry(updates["expires_at"])
    for field, value in updates.items():
        setattr(announcement, field, value)
    database.commit()
    return announcement


def publish_draft(
    database: Session,
    organization_id: int,
    announcement_id: int,
    actor: User,
) -> Announcement:
    _manager_membership(database, organization_id, actor)
    announcement = database.scalar(
        _announcement_query(organization_id).where(
            Announcement.id == announcement_id
        )
    )
    if announcement is None:
        raise AnnouncementNotFound
    if announcement.status == AnnouncementStatus.PUBLISHED.value:
        return announcement
    if announcement.status != AnnouncementStatus.DRAFT.value:
        raise AnnouncementConflict("Only draft announcements can be published.")
    _validate_expiry(announcement.expires_at)
    if not announcement.title.strip() or not announcement.body.strip():
        raise AnnouncementInvalid("Title and content must not be blank.")
    announcement.status = AnnouncementStatus.PUBLISHED.value
    announcement.published_at = datetime.now(UTC)
    _notify_announcement_recipients(database, announcement)
    database.commit()
    return announcement


def archive_announcement(
    database: Session,
    organization_id: int,
    announcement_id: int,
    actor: User,
) -> Announcement:
    _manager_membership(database, organization_id, actor)
    announcement = database.scalar(
        _announcement_query(organization_id).where(
            Announcement.id == announcement_id
        )
    )
    if announcement is None:
        raise AnnouncementNotFound
    if announcement.status == AnnouncementStatus.ARCHIVED.value:
        return announcement
    announcement.status = AnnouncementStatus.ARCHIVED.value
    announcement.is_pinned = False
    database.commit()
    return announcement


def set_announcement_pinned(
    database: Session,
    organization_id: int,
    announcement_id: int,
    actor: User,
    *,
    is_pinned: bool,
) -> Announcement:
    _manager_membership(database, organization_id, actor)
    announcement = database.scalar(
        _announcement_query(organization_id).where(
            Announcement.id == announcement_id
        )
    )
    if announcement is None:
        raise AnnouncementNotFound
    if announcement.status == AnnouncementStatus.ARCHIVED.value and is_pinned:
        raise AnnouncementConflict("Archived announcements cannot be pinned.")
    if announcement.is_pinned != is_pinned:
        announcement.is_pinned = is_pinned
        database.commit()
    return announcement


def list_member_announcements(
    database: Session,
    organization_id: int,
    user: User,
    *,
    category: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Announcement], int]:
    membership = _membership(database, organization_id, user)
    eligible = _eligible_audiences(membership.role)
    now = datetime.now(UTC)
    query = _announcement_query(organization_id).where(
        Announcement.status == AnnouncementStatus.PUBLISHED.value,
        Announcement.audience.in_(eligible),
        (Announcement.expires_at.is_(None) | (Announcement.expires_at > now)),
    )
    if category is not None:
        query = query.where(Announcement.category == category)
    total = database.scalar(
        select(func.count()).select_from(query.subquery())
    ) or 0
    items = list(
        database.scalars(
            query.order_by(
                Announcement.is_pinned.desc(),
                Announcement.published_at.desc(),
                Announcement.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def get_member_announcement(
    database: Session,
    organization_id: int,
    announcement_id: int,
    user: User,
) -> Announcement:
    membership = _membership(database, organization_id, user)
    announcement = database.scalar(
        _announcement_query(organization_id).where(
            Announcement.id == announcement_id,
            Announcement.status == AnnouncementStatus.PUBLISHED.value,
            Announcement.audience.in_(_eligible_audiences(membership.role)),
            (Announcement.expires_at.is_(None) | (Announcement.expires_at > datetime.now(UTC))),
        )
    )
    if announcement is None:
        raise AnnouncementNotFound
    return announcement


def list_managed_announcements(
    database: Session,
    organization_id: int,
    actor: User,
    *,
    status_filter: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Announcement], int]:
    _manager_membership(database, organization_id, actor)
    query = _announcement_query(organization_id)
    if status_filter is not None:
        query = query.where(Announcement.status == status_filter)
    total = database.scalar(
        select(func.count()).select_from(query.subquery())
    ) or 0
    items = list(
        database.scalars(
            query.order_by(
                Announcement.created_at.desc(),
                Announcement.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def list_notifications(
    database: Session,
    organization_id: int,
    recipient: User,
    *,
    unread_only: bool,
    limit: int,
    offset: int,
) -> tuple[list[Notification], int]:
    _membership(database, organization_id, recipient)
    query = select(Notification).where(
        Notification.organization_id == organization_id,
        Notification.recipient_user_id == recipient.id,
    )
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    total = database.scalar(
        select(func.count()).select_from(query.subquery())
    ) or 0
    items = list(
        database.scalars(
            query.order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def unread_count(database: Session, organization_id: int, recipient: User) -> int:
    _membership(database, organization_id, recipient)
    return database.scalar(
        select(func.count(Notification.id)).where(
            Notification.organization_id == organization_id,
            Notification.recipient_user_id == recipient.id,
            Notification.read_at.is_(None),
        )
    ) or 0


def mark_notification_read(
    database: Session,
    organization_id: int,
    notification_id: int,
    recipient: User,
) -> Notification:
    _membership(database, organization_id, recipient)
    notification = database.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.organization_id == organization_id,
            Notification.recipient_user_id == recipient.id,
        )
    )
    if notification is None:
        raise AnnouncementNotFound
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        database.commit()
    return notification


def mark_all_notifications_read(
    database: Session, organization_id: int, recipient: User
) -> int:
    _membership(database, organization_id, recipient)
    result = database.execute(
        update(Notification)
        .where(
            Notification.organization_id == organization_id,
            Notification.recipient_user_id == recipient.id,
            Notification.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    database.commit()
    return result.rowcount or 0


def notify_maintenance_assignment(
    database: Session,
    request: MaintenanceRequest,
    assignment_id: int,
    recipient_user_id: int,
    actor_user_id: int,
    *,
    reassigned: bool,
) -> None:
    if recipient_user_id == actor_user_id:
        return
    title = "Maintenance request reassigned" if reassigned else "Maintenance request assigned"
    _add_notification(
        database,
        organization_id=request.organization_id,
        recipient_user_id=recipient_user_id,
        notification_type="MAINTENANCE_ASSIGNED",
        title=title,
        message=request.title,
        event_key=f"maintenance-assignment:{assignment_id}:{recipient_user_id}",
        resource_type="MAINTENANCE_REQUEST",
        resource_id=request.id,
    )
    _email_user(
        database,
        recipient_user_id,
        "New job assigned to you" if not reassigned else "A job was reassigned to you",
        f"\u201c{request.title}\u201d is now in your Assigned work.",
        "/app/staff",
    )


def notify_maintenance_status(
    database: Session,
    request: MaintenanceRequest,
    transition_id: int,
    actor_user_id: int,
) -> None:
    if request.created_by is None:  # public QR report: the reporter has no account
        return
    if request.created_by == actor_user_id or not _is_active_recipient(
        database, request.organization_id, request.created_by
    ):
        return
    _add_notification(
        database,
        organization_id=request.organization_id,
        recipient_user_id=request.created_by,
        notification_type="MAINTENANCE_STATUS",
        title=f"Maintenance update: {request.status.value.replace('_', ' ').title()}",
        message=request.title,
        event_key=f"maintenance-status:{transition_id}:{request.created_by}",
        resource_type="MAINTENANCE_REQUEST",
        resource_id=request.id,
    )
    status_text = {
        "ASSIGNED": "has been assigned to a technician",
        "IN_PROGRESS": "is being worked on now",
        "ON_HOLD": "is on hold for the moment",
        "COMPLETED": "has been completed",
        "CANCELLED": "was cancelled",
    }.get(request.status.value, f"is now {request.status.value.replace('_', ' ').lower()}")
    _email_user(
        database,
        request.created_by,
        f"Your request {status_text}",
        f"\u201c{request.title}\u201d {status_text}. Open Room issues to see the full timeline.",
        "/app/resident",
    )


def notify_booking_status(
    database: Session,
    booking: RoomBooking,
    transition_id: int,
    actor: User,
    *,
    resident_cancel: bool,
) -> None:
    status_text = booking.status.value.lower()
    if resident_cancel:
        from app.core.scopes import managers_covering

        # v2 stage 3: only managers whose area includes the space (fallback: all).
        recipients = managers_covering(
            database, booking.organization_id, booking.room, exclude_user_id=actor.id
        )
        for recipient_id in recipients:
            _add_notification(
                database,
                organization_id=booking.organization_id,
                recipient_user_id=recipient_id,
                notification_type="BOOKING_CANCELLED",
                title="Booking cancelled",
                message=f"{booking.room.name} was cancelled by the requester.",
                event_key=f"booking-status:{transition_id}:{recipient_id}",
                resource_type="BOOKING",
                resource_id=booking.id,
            )
        return
    if booking.booked_by_user_id == actor.id:
        return
    if not _is_active_recipient(
        database, booking.organization_id, booking.booked_by_user_id
    ):
        return
    messages = {
        "CONFIRMED": f"Your booking for {booking.room.name} was approved.",
        "REJECTED": f"Your booking for {booking.room.name} was declined.",
        "CANCELLED": f"Your booking for {booking.room.name} was cancelled.",
    }
    if booking.status.value not in messages:
        return
    _add_notification(
        database,
        organization_id=booking.organization_id,
        recipient_user_id=booking.booked_by_user_id,
        notification_type=f"BOOKING_{booking.status.value}",
        title=f"Booking {status_text}",
        message=messages[booking.status.value],
        event_key=f"booking-status:{transition_id}:{booking.booked_by_user_id}",
        resource_type="BOOKING",
        resource_id=booking.id,
    )
