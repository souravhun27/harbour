"""Resident-to-management conversations (text only)."""
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import MANAGEMENT_ROLES, MembershipRole, MembershipStatus
from app.db.models import (
    Conversation,
    ConversationMessage,
    ConversationRead,
    OrganizationMembership,
    User,
)
from app.services.announcements import _add_notification
from app.services.experience import (
    ExperienceForbidden,
    ExperienceInvalid,
    ExperienceNotFound,
    _active_membership,
)


def _access(
    database: Session, organization_id: int, user: User
) -> tuple[OrganizationMembership, bool]:
    membership, _ = _active_membership(database, organization_id, user)
    if membership.role == MembershipRole.STAFF:
        raise ExperienceForbidden
    return membership, membership.role in MANAGEMENT_ROLES


def _conversation(
    database: Session, organization_id: int, conversation_id: int, user: User, is_manager: bool
) -> Conversation:
    conversation = database.scalar(
        select(Conversation).where(
            Conversation.organization_id == organization_id,
            Conversation.id == conversation_id,
        )
    )
    if conversation is None or (not is_manager and conversation.resident_user_id != user.id):
        raise ExperienceNotFound
    return conversation


def _clean(value: str, limit: int, what: str) -> str:
    value = value.strip()
    if not value:
        raise ExperienceInvalid(f"{what} cannot be blank.")
    if len(value) > limit:
        raise ExperienceInvalid(f"{what} must be {limit} characters or fewer.")
    return value


def _unread_ids(
    database: Session, organization_id: int, user: User, is_manager: bool
) -> set[int]:
    """Conversations with a message from the other side newer than the read marker."""
    latest = (
        select(
            ConversationMessage.conversation_id,
            func.max(ConversationMessage.id).label("latest_id"),
        )
        .where(
            ConversationMessage.organization_id == organization_id,
            ConversationMessage.from_resident.is_(is_manager),
        )
        .group_by(ConversationMessage.conversation_id)
        .subquery()
    )
    query = (
        select(latest.c.conversation_id)
        .join(Conversation, Conversation.id == latest.c.conversation_id)
        .outerjoin(
            ConversationRead,
            (ConversationRead.conversation_id == latest.c.conversation_id)
            & (ConversationRead.user_id == user.id),
        )
        .where(latest.c.latest_id > func.coalesce(ConversationRead.last_read_message_id, 0))
    )
    if not is_manager:
        query = query.where(Conversation.resident_user_id == user.id)
    return set(database.scalars(query))


def _message_view(message: ConversationMessage, viewer: User, names: dict[int, str]) -> dict:
    return {
        "id": message.id,
        "body": message.body,
        "from_resident": message.from_resident,
        "sender_name": names.get(message.sender_user_id, "Former member"),
        "is_mine": message.sender_user_id == viewer.id,
        "created_at": message.created_at,
    }


def _names(database: Session, user_ids: set[int]) -> dict[int, str]:
    if not user_ids:
        return {}
    return {
        row.id: row.full_name
        for row in database.execute(select(User.id, User.full_name).where(User.id.in_(user_ids)))
    }


def _summary(conversation: Conversation, names: dict[int, str], unread: bool) -> dict:
    return {
        "id": conversation.id,
        "subject": conversation.subject,
        "status": conversation.status,
        "resident_user_id": conversation.resident_user_id,
        "resident_name": names.get(conversation.resident_user_id, "Former member"),
        "last_message_at": conversation.last_message_at,
        "created_at": conversation.created_at,
        "unread": unread,
    }


def _notify(
    database: Session,
    conversation: Conversation,
    message: ConversationMessage,
    sender: User,
) -> None:
    if message.from_resident:
        recipients = list(
            database.scalars(
                select(OrganizationMembership.user_id)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.organization_id == conversation.organization_id,
                    OrganizationMembership.role.in_(MANAGEMENT_ROLES),
                    OrganizationMembership.status == MembershipStatus.ACTIVE,
                    User.is_active.is_(True),
                    User.id != sender.id,
                )
            )
        )
        title = "New resident message"
        text = f"{sender.full_name} sent a message: {conversation.subject}"
    else:
        recipients = [conversation.resident_user_id]
        title = "Reply from management"
        text = f"Management replied: {conversation.subject}"
    for recipient in recipients:
        _add_notification(
            database,
            organization_id=conversation.organization_id,
            recipient_user_id=recipient,
            notification_type="CONVERSATION_MESSAGE",
            title=title,
            message=text[:500],
            event_key=f"conversation-message:{message.id}:{recipient}",
            resource_type="CONVERSATION",
            resource_id=conversation.id,
        )


def _post(
    database: Session,
    conversation: Conversation,
    sender: User,
    body: str,
    from_resident: bool,
) -> ConversationMessage:
    now = datetime.now(UTC)
    message = ConversationMessage(
        organization_id=conversation.organization_id,
        conversation_id=conversation.id,
        sender_user_id=sender.id,
        from_resident=from_resident,
        body=body,
        created_at=now,
    )
    database.add(message)
    database.flush()
    conversation.last_message_at = now
    _notify(database, conversation, message, sender)
    _mark_read(database, conversation.id, sender.id, message.id)
    return message


def _mark_read(database: Session, conversation_id: int, user_id: int, message_id: int) -> None:
    marker = database.get(ConversationRead, (conversation_id, user_id))
    if marker is None:
        database.add(
            ConversationRead(
                conversation_id=conversation_id,
                user_id=user_id,
                last_read_message_id=message_id,
            )
        )
    elif marker.last_read_message_id < message_id:
        marker.last_read_message_id = message_id


def start_conversation(
    database: Session, organization_id: int, user: User, subject: str, body: str
) -> dict:
    membership, is_manager = _access(database, organization_id, user)
    if is_manager:
        raise ExperienceForbidden
    now = datetime.now(UTC)
    conversation = Conversation(
        organization_id=organization_id,
        resident_user_id=user.id,
        subject=_clean(subject, 160, "Subject"),
        status="OPEN",
        last_message_at=now,
    )
    database.add(conversation)
    database.flush()
    _post(database, conversation, user, _clean(body, 2000, "Message"), True)
    database.commit()
    return get_conversation(database, organization_id, conversation.id, user)


def list_conversations(
    database: Session,
    organization_id: int,
    user: User,
    *,
    status_filter: str | None,
    limit: int,
    offset: int,
) -> dict:
    _, is_manager = _access(database, organization_id, user)
    query = select(Conversation).where(Conversation.organization_id == organization_id)
    if not is_manager:
        query = query.where(Conversation.resident_user_id == user.id)
    if status_filter:
        query = query.where(Conversation.status == status_filter)
    total = database.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(
        database.scalars(
            query.order_by(Conversation.last_message_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    unread = _unread_ids(database, organization_id, user, is_manager)
    names = _names(database, {item.resident_user_id for item in items})
    return {
        "items": [_summary(item, names, item.id in unread) for item in items],
        "total": total,
        "unread_count": len(unread),
    }


def unread_count(database: Session, organization_id: int, user: User) -> int:
    _, is_manager = _access(database, organization_id, user)
    return len(_unread_ids(database, organization_id, user, is_manager))


def get_conversation(
    database: Session, organization_id: int, conversation_id: int, user: User
) -> dict:
    _, is_manager = _access(database, organization_id, user)
    conversation = _conversation(database, organization_id, conversation_id, user, is_manager)
    messages = list(
        database.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation.id)
            .order_by(ConversationMessage.id)
        )
    )
    names = _names(
        database, {m.sender_user_id for m in messages} | {conversation.resident_user_id}
    )
    if messages:
        _mark_read(database, conversation.id, user.id, messages[-1].id)
        database.commit()
    return {
        **_summary(conversation, names, False),
        "messages": [_message_view(message, user, names) for message in messages],
    }


def send_message(
    database: Session, organization_id: int, conversation_id: int, user: User, body: str
) -> dict:
    _, is_manager = _access(database, organization_id, user)
    conversation = _conversation(database, organization_id, conversation_id, user, is_manager)
    text = _clean(body, 2000, "Message")
    if conversation.status == "RESOLVED":
        if is_manager:
            raise ExperienceInvalid("Reopen this conversation before replying.")
        conversation.status = "OPEN"
        conversation.resolved_at = None
        conversation.resolved_by_user_id = None
    _post(database, conversation, user, text, not is_manager)
    database.commit()
    return get_conversation(database, organization_id, conversation_id, user)


def set_status(
    database: Session, organization_id: int, conversation_id: int, user: User, resolved: bool
) -> dict:
    _, is_manager = _access(database, organization_id, user)
    if not is_manager:
        raise ExperienceForbidden
    conversation = _conversation(database, organization_id, conversation_id, user, True)
    conversation.status = "RESOLVED" if resolved else "OPEN"
    conversation.resolved_at = datetime.now(UTC) if resolved else None
    conversation.resolved_by_user_id = user.id if resolved else None
    database.commit()
    return get_conversation(database, organization_id, conversation_id, user)
