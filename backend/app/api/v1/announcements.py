from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.models import Announcement, Notification, User
from app.db.session import get_db
from app.schemas.announcements import (
    AnnouncementCreate,
    AnnouncementList,
    AnnouncementPatch,
    AnnouncementView,
    NotificationList,
    NotificationView,
    ReadAllView,
    UnreadCountView,
)
from app.services import announcements as service


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, service.AnnouncementNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Announcement or notification not found",
        ) from None
    if isinstance(error, service.AnnouncementForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, service.AnnouncementConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from None
    if isinstance(error, service.AnnouncementInvalid):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (
        service.AnnouncementNotFound,
        service.AnnouncementForbidden,
        service.AnnouncementConflict,
        service.AnnouncementInvalid,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


def _announcement_view(announcement: Announcement) -> AnnouncementView:
    return AnnouncementView(
        id=announcement.id,
        organization_id=announcement.organization_id,
        title=announcement.title,
        body=announcement.body,
        category=announcement.category,
        audience=announcement.audience,
        status=announcement.status,
        is_pinned=announcement.is_pinned,
        created_by_name=announcement.created_by.full_name,
        created_at=announcement.created_at,
        updated_at=announcement.updated_at,
        published_at=announcement.published_at,
        expires_at=announcement.expires_at,
    )


def _notification_view(notification: Notification) -> NotificationView:
    return NotificationView(
        id=notification.id,
        notification_type=notification.notification_type,
        title=notification.title,
        message=notification.message,
        read_at=notification.read_at,
        created_at=notification.created_at,
        resource_type=notification.resource_type,
        resource_id=notification.resource_id,
        destination=notification.destination,
    )


@router.get(
    "/{organization_id}/announcements",
    response_model=AnnouncementList,
)
def get_announcements(
    organization_id: int,
    category: str | None = Query(
        default=None,
        pattern="^(GENERAL|MAINTENANCE|SAFETY|EVENT|FACILITY|POLICY)$",
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementList:
    items, total = _call(
        service.list_member_announcements,
        database,
        organization_id,
        current_user,
        category=category,
        limit=limit,
        offset=offset,
    )
    return AnnouncementList(
        items=[_announcement_view(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{organization_id}/announcements/manage",
    response_model=AnnouncementList,
)
def get_managed_announcements(
    organization_id: int,
    announcement_status: str | None = Query(
        default=None,
        alias="status",
        pattern="^(DRAFT|PUBLISHED|ARCHIVED)$",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementList:
    items, total = _call(
        service.list_managed_announcements,
        database,
        organization_id,
        current_user,
        status_filter=announcement_status,
        limit=limit,
        offset=offset,
    )
    return AnnouncementList(
        items=[_announcement_view(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{organization_id}/announcements/{announcement_id}",
    response_model=AnnouncementView,
)
def get_announcement(
    organization_id: int,
    announcement_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.get_member_announcement,
        database,
        organization_id,
        announcement_id,
        current_user,
    )
    return _announcement_view(announcement)


@router.post(
    "/{organization_id}/announcements",
    response_model=AnnouncementView,
    status_code=status.HTTP_201_CREATED,
)
def create_announcement(
    organization_id: int,
    payload: AnnouncementCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.create_draft, database, organization_id, current_user, payload
    )
    return _announcement_view(announcement)


@router.patch(
    "/{organization_id}/announcements/{announcement_id}",
    response_model=AnnouncementView,
)
def patch_announcement(
    organization_id: int,
    announcement_id: int,
    payload: AnnouncementPatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.update_draft,
        database,
        organization_id,
        announcement_id,
        current_user,
        payload,
    )
    return _announcement_view(announcement)


@router.post(
    "/{organization_id}/announcements/{announcement_id}/publish",
    response_model=AnnouncementView,
)
def publish_announcement(
    organization_id: int,
    announcement_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.publish_draft,
        database,
        organization_id,
        announcement_id,
        current_user,
    )
    return _announcement_view(announcement)


@router.post(
    "/{organization_id}/announcements/{announcement_id}/archive",
    response_model=AnnouncementView,
)
def archive_announcement(
    organization_id: int,
    announcement_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.archive_announcement,
        database,
        organization_id,
        announcement_id,
        current_user,
    )
    return _announcement_view(announcement)


@router.post(
    "/{organization_id}/announcements/{announcement_id}/pin",
    response_model=AnnouncementView,
)
def pin_announcement(
    organization_id: int,
    announcement_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.set_announcement_pinned,
        database,
        organization_id,
        announcement_id,
        current_user,
        is_pinned=True,
    )
    return _announcement_view(announcement)


@router.post(
    "/{organization_id}/announcements/{announcement_id}/unpin",
    response_model=AnnouncementView,
)
def unpin_announcement(
    organization_id: int,
    announcement_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AnnouncementView:
    announcement = _call(
        service.set_announcement_pinned,
        database,
        organization_id,
        announcement_id,
        current_user,
        is_pinned=False,
    )
    return _announcement_view(announcement)


@router.get(
    "/{organization_id}/notifications",
    response_model=NotificationList,
)
def get_notifications(
    organization_id: int,
    unread_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> NotificationList:
    items, total = _call(
        service.list_notifications,
        database,
        organization_id,
        current_user,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    return NotificationList(
        items=[_notification_view(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{organization_id}/notifications/unread-count",
    response_model=UnreadCountView,
)
def get_unread_count(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> UnreadCountView:
    count = _call(service.unread_count, database, organization_id, current_user)
    return UnreadCountView(unread_count=count)


@router.patch(
    "/{organization_id}/notifications/{notification_id}/read",
    response_model=NotificationView,
)
def mark_notification_read(
    organization_id: int,
    notification_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> NotificationView:
    notification = _call(
        service.mark_notification_read,
        database,
        organization_id,
        notification_id,
        current_user,
    )
    return _notification_view(notification)


@router.post(
    "/{organization_id}/notifications/read-all",
    response_model=ReadAllView,
)
def mark_all_notifications_read(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> ReadAllView:
    count = _call(
        service.mark_all_notifications_read,
        database,
        organization_id,
        current_user,
    )
    return ReadAllView(updated_count=count)
