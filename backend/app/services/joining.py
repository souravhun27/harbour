"""How residents join (Harbour v2 joining).

Three ways in, all ending with the resident linked to their flat:

1. **Invite link** — a manager invites by email and picks the flat
   (see :mod:`app.services.invitations`).
2. **Add resident** — the same, from the "Add resident" form (name, email,
   flat); the person appears under "Waiting to join" until they accept.
3. **Join code** — a manager shares a code for a building (or the whole
   organization). The resident enters it, picks their flat and creates an
   account. That makes a *join request*; nobody gets access until a manager
   whose area covers that flat approves it.

Rules: managers create codes and decide requests only inside their own area;
owner and co-admins everywhere. Codes can be switched off and can expire.
Everything is audit-logged.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.authz import AccessContext
from app.core.scopes import Scope, scope_for
from app.core.security import hash_password
from app.db.enums import JoinRequestStatus, MembershipRole, MembershipStatus, RoomType
from app.db.models import (
    AuditLog,
    Building,
    JoinCode,
    JoinRequest,
    Organization,
    OrganizationMembership,
    Room,
    User,
)

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
CODE_LENGTH = 8


class JoinInvalid(Exception):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class JoinNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def normalize_code(raw: str) -> str:
    return "".join(ch for ch in (raw or "").upper() if ch.isalnum())


def display_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}" if len(code) == CODE_LENGTH else code


def _audit(database: Session, organization_id: int, actor_id: int | None, action: str, entity: str, entity_id: int, details: dict) -> None:
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_id,
            action=action,
            entity_type=entity,
            entity_id=str(entity_id),
            details=details,
        )
    )


def room_label(database: Session, room: Room | None) -> str | None:
    if room is None:
        return None
    building = database.get(Building, room.building_id) if room.building_id else None
    return f"{room.name} · {building.name}" if building else room.name


def _code_covered(scope: Scope, code: JoinCode) -> bool:
    if scope.whole_organization:
        return True
    return code.building_id is not None and code.building_id in scope.building_ids


# ------------------------------------------------------------------- codes
def _code_view(database: Session, code: JoinCode) -> dict[str, Any]:
    building = database.get(Building, code.building_id) if code.building_id else None
    expires = _aware(code.expires_at)
    return {
        "id": code.id,
        "code": display_code(code.code),
        "building_id": code.building_id,
        "building_name": building.name if building else None,
        "is_active": code.is_active,
        "expired": expires is not None and expires <= _now(),
        "expires_at": code.expires_at,
        "uses": code.uses,
        "created_at": code.created_at,
    }


def list_codes(database: Session, context: AccessContext) -> list[dict[str, Any]]:
    scope = scope_for(database, context.membership)
    codes = database.scalars(
        select(JoinCode).where(JoinCode.organization_id == context.organization.id).order_by(JoinCode.created_at.desc())
    ).all()
    return [_code_view(database, code) for code in codes if _code_covered(scope, code)]


def create_code(database: Session, context: AccessContext, building_id: int | None, expires_in_days: int | None) -> dict[str, Any]:
    organization = context.organization
    scope = scope_for(database, context.membership)
    if building_id is not None:
        building = database.get(Building, building_id)
        if building is None or building.organization_id != organization.id or not building.is_active:
            raise JoinInvalid("Choose a building of this workspace", status_code=422)
        if not (scope.whole_organization or building_id in scope.building_ids):
            raise JoinInvalid("This building is outside your area", status_code=403)
    elif not scope.whole_organization:
        raise JoinInvalid("Choose one of your buildings for this code", status_code=403)
    for _ in range(10):
        value = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if database.scalar(select(JoinCode.id).where(JoinCode.code == value)) is None:
            break
    code = JoinCode(
        organization_id=organization.id,
        building_id=building_id,
        code=value,
        is_active=True,
        expires_at=_now() + timedelta(days=expires_in_days) if expires_in_days else None,
        created_by_user_id=context.user.id,
    )
    database.add(code)
    database.flush()
    _audit(database, organization.id, context.user.id, "JOIN_CODE_CREATED", "JOIN_CODE", code.id, {"building_id": building_id})
    database.commit()
    return _code_view(database, code)


def set_code_active(database: Session, context: AccessContext, code_id: int, is_active: bool) -> dict[str, Any]:
    code = database.get(JoinCode, code_id)
    if code is None or code.organization_id != context.organization.id:
        raise JoinNotFound
    if not _code_covered(scope_for(database, context.membership), code):
        raise JoinNotFound
    code.is_active = is_active
    _audit(database, code.organization_id, context.user.id, "JOIN_CODE_ON" if is_active else "JOIN_CODE_OFF", "JOIN_CODE", code.id, {})
    database.commit()
    return _code_view(database, code)


# ------------------------------------------------------------- public side
def _usable_code(database: Session, raw: str) -> tuple[JoinCode, Organization]:
    value = normalize_code(raw)
    if len(value) != CODE_LENGTH:
        raise JoinNotFound
    code = database.scalar(select(JoinCode).where(JoinCode.code == value))
    if code is None or not code.is_active:
        raise JoinNotFound
    expires = _aware(code.expires_at)
    if expires is not None and expires <= _now():
        raise JoinNotFound
    organization = database.get(Organization, code.organization_id)
    if organization is None or not organization.is_active or organization.deleted_at is not None:
        raise JoinNotFound
    return code, organization


def _flats(database: Session, code: JoinCode) -> list[Room]:
    conditions = [Room.organization_id == code.organization_id, Room.is_active.is_(True)]
    if code.building_id is not None:
        conditions.append(Room.building_id == code.building_id)
    rooms = database.scalars(select(Room).where(*conditions).order_by(Room.name)).all()
    homes = [room for room in rooms if room.room_type == RoomType.ACCOMMODATION]
    return homes or [room for room in rooms if room.room_type != RoomType.COMMON]


def preview_code(database: Session, raw: str) -> dict[str, Any]:
    code, organization = _usable_code(database, raw)
    building = database.get(Building, code.building_id) if code.building_id else None
    return {
        "code": display_code(code.code),
        "organization_name": organization.name,
        "organization_slug": organization.slug,
        "building_name": building.name if building else None,
        "flats": [{"id": room.id, "label": room_label(database, room)} for room in _flats(database, code)],
    }


def _check_flat(database: Session, code: JoinCode, room_id: int | None) -> Room | None:
    if room_id is None:
        return None
    room = next((r for r in _flats(database, code) if r.id == room_id), None)
    if room is None:
        raise JoinInvalid("Choose your flat from the list", status_code=422)
    return room


def _notify_managers(database: Session, request: JoinRequest, room: Room | None, person: User) -> None:
    from app.core.scopes import managers_covering
    from app.services.announcements import _add_notification

    where = room_label(database, room) or "no flat chosen"
    for recipient_id in managers_covering(database, request.organization_id, room):
        _add_notification(
            database,
            organization_id=request.organization_id,
            recipient_user_id=recipient_id,
            notification_type="JOIN_REQUEST",
            title=f"{person.full_name} wants to join",
            message=f"Join code request for {where}. Approve or decline it on the Members page.",
            event_key=f"join-request:{request.id}:{recipient_id}",
            resource_type="JOIN_REQUEST",
            resource_id=request.id,
        )


def _new_request(database: Session, code: JoinCode, user: User, room: Room | None, note: str | None) -> JoinRequest:
    member = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == code.organization_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    if member is not None and member.status == MembershipStatus.ACTIVE:
        raise JoinInvalid("You're already a member of this workspace. Sign in to open it.")
    pending = database.scalar(
        select(JoinRequest.id).where(
            JoinRequest.organization_id == code.organization_id,
            JoinRequest.user_id == user.id,
            JoinRequest.status == JoinRequestStatus.PENDING,
        )
    )
    if pending is not None:
        raise JoinInvalid("Your request is already waiting for a manager.")
    request = JoinRequest(
        organization_id=code.organization_id,
        join_code_id=code.id,
        user_id=user.id,
        room_id=room.id if room else None,
        note=(note or "").strip()[:300] or None,
        status=JoinRequestStatus.PENDING,
    )
    database.add(request)
    code.uses = (code.uses or 0) + 1
    database.flush()
    # Not a member yet, so the audit entry has no actor (the log links actors
    # to memberships); the person is recorded in the details instead.
    _audit(database, code.organization_id, None, "JOIN_REQUESTED", "JOIN_REQUEST", request.id,
           {"user_id": user.id, "room_id": request.room_id, "join_code_id": code.id})
    _notify_managers(database, request, room, user)
    return request


def request_as_new_user(
    database: Session, raw_code: str, *, full_name: str, email: str, password: str, room_id: int | None, note: str | None
) -> dict[str, Any]:
    code, organization = _usable_code(database, raw_code)
    room = _check_flat(database, code, room_id)
    clean_email = email.strip().lower()
    if database.scalar(select(User.id).where(func.lower(User.email) == clean_email)) is not None:
        raise JoinInvalid("An account with this email already exists. Sign in first, then enter the code again.")
    try:
        user = User(email=clean_email, full_name=full_name.strip(), password_hash=hash_password(password), is_active=True)
        database.add(user)
        database.flush()
        request = _new_request(database, code, user, room, note)
        database.commit()
    except IntegrityError:
        database.rollback()
        raise JoinInvalid("This request couldn't be sent. Try again.") from None
    return _request_view(database, request, organization)


def request_as_existing_user(
    database: Session, raw_code: str, user: User, *, room_id: int | None, note: str | None
) -> dict[str, Any]:
    code, organization = _usable_code(database, raw_code)
    room = _check_flat(database, code, room_id)
    try:
        request = _new_request(database, code, user, room, note)
        database.commit()
    except IntegrityError:
        database.rollback()
        raise JoinInvalid("Your request is already waiting for a manager.") from None
    return _request_view(database, request, organization)


def _request_view(database: Session, request: JoinRequest, organization: Organization | None = None) -> dict[str, Any]:
    organization = organization or database.get(Organization, request.organization_id)
    room = database.get(Room, request.room_id) if request.room_id else None
    user = database.get(User, request.user_id)
    return {
        "id": request.id,
        "organization_id": request.organization_id,
        "organization_name": organization.name if organization else None,
        "status": request.status.value,
        "room_id": request.room_id,
        "room_label": room_label(database, room),
        "note": request.note,
        "full_name": user.full_name if user else None,
        "email": user.email if user else None,
        "created_at": request.created_at,
        "decided_at": request.decided_at,
    }


def my_requests(database: Session, user: User) -> list[dict[str, Any]]:
    rows = database.scalars(
        select(JoinRequest).where(JoinRequest.user_id == user.id).order_by(JoinRequest.created_at.desc()).limit(20)
    ).all()
    views = []
    for row in rows:
        view = _request_view(database, row)
        view.pop("email"), view.pop("full_name")
        views.append(view)
    return views


def cancel_my_request(database: Session, user: User, request_id: int) -> dict[str, Any]:
    request = database.get(JoinRequest, request_id)
    if request is None or request.user_id != user.id:
        raise JoinNotFound
    if request.status != JoinRequestStatus.PENDING:
        raise JoinInvalid("This request was already decided")
    request.status = JoinRequestStatus.CANCELLED
    request.decided_at = _now()
    database.commit()
    return _request_view(database, request)


# ------------------------------------------------------------ manager side
def _request_in_scope(database: Session, scope: Scope, request: JoinRequest) -> bool:
    if scope.whole_organization:
        return True
    room = database.get(Room, request.room_id) if request.room_id else None
    return room is not None and scope.covers_room(room)


def list_requests(database: Session, context: AccessContext, status: JoinRequestStatus | None) -> list[dict[str, Any]]:
    scope = scope_for(database, context.membership)
    statement = select(JoinRequest).where(JoinRequest.organization_id == context.organization.id)
    if status is not None:
        statement = statement.where(JoinRequest.status == status)
    rows = database.scalars(statement.order_by(JoinRequest.created_at.desc()).limit(200)).all()
    return [_request_view(database, row, context.organization) for row in rows if _request_in_scope(database, scope, row)]


def decide_request(
    database: Session, context: AccessContext, request_id: int, *, approve: bool, room_id: int | None = None
) -> dict[str, Any]:
    organization = context.organization
    request = database.get(JoinRequest, request_id)
    if request is None or request.organization_id != organization.id:
        raise JoinNotFound
    scope = scope_for(database, context.membership)
    if not _request_in_scope(database, scope, request):
        raise JoinNotFound
    if request.status != JoinRequestStatus.PENDING:
        raise JoinInvalid("This request was already decided")
    if approve and room_id is not None and room_id != request.room_id:
        room = database.get(Room, room_id)
        if room is None or room.organization_id != organization.id or not room.is_active:
            raise JoinInvalid("Choose a flat of this workspace", status_code=422)
        if not scope.covers_room(room):
            raise JoinInvalid("This flat is outside your area", status_code=403)
        request.room_id = room.id
    request.status = JoinRequestStatus.APPROVED if approve else JoinRequestStatus.REJECTED
    request.decided_by_user_id = context.user.id
    request.decided_at = _now()
    if approve:
        membership = database.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == request.user_id,
            )
        )
        if membership is not None and membership.status == MembershipStatus.ACTIVE:
            raise JoinInvalid("This person is already a member")
        if membership is None:
            membership = OrganizationMembership(
                organization_id=organization.id, user_id=request.user_id, role=MembershipRole.RESIDENT,
                status=MembershipStatus.ACTIVE,
            )
            database.add(membership)
        else:
            membership.role = MembershipRole.RESIDENT
            membership.status = MembershipStatus.ACTIVE
        membership.home_room_id = request.room_id
        database.flush()
    _audit(database, organization.id, context.user.id, "JOIN_APPROVED" if approve else "JOIN_DECLINED",
           "JOIN_REQUEST", request.id, {"user_id": request.user_id, "room_id": request.room_id})
    database.commit()
    return _request_view(database, request, organization)


# -------------------------------------------------------------- home flat
def flat_options(database: Session, context: AccessContext) -> list[dict[str, Any]]:
    """Rooms the caller may link a resident to (inside their area)."""
    scope = scope_for(database, context.membership)
    rooms = database.scalars(
        select(Room)
        .where(Room.organization_id == context.organization.id, Room.is_active.is_(True), scope.room_condition())
        .order_by(Room.name)
    ).all()
    homes = [room for room in rooms if room.room_type == RoomType.ACCOMMODATION]
    chosen = homes or [room for room in rooms if room.room_type != RoomType.COMMON]
    return [{"id": room.id, "label": room_label(database, room)} for room in chosen]


def set_home_room(database: Session, context: AccessContext, membership_id: int, room_id: int | None) -> dict[str, Any]:
    organization = context.organization
    target = database.get(OrganizationMembership, membership_id)
    if target is None or target.organization_id != organization.id:
        raise JoinNotFound
    if target.role != MembershipRole.RESIDENT:
        raise JoinInvalid("Only residents are linked to a flat", status_code=422)
    scope = scope_for(database, context.membership)
    current = database.get(Room, target.home_room_id) if target.home_room_id else None
    if current is not None and not scope.covers_room(current):
        raise JoinInvalid("This resident lives outside your area", status_code=403)
    room = None
    if room_id is not None:
        room = database.get(Room, room_id)
        if room is None or room.organization_id != organization.id or not room.is_active:
            raise JoinInvalid("Choose a flat of this workspace", status_code=422)
        if not scope.covers_room(room):
            raise JoinInvalid("This flat is outside your area", status_code=403)
    previous = target.home_room_id
    target.home_room_id = room.id if room else None
    _audit(database, organization.id, context.user.id, "HOME_FLAT_CHANGED", "ORGANIZATION_MEMBERSHIP", target.id,
           {"from": previous, "to": target.home_room_id})
    database.commit()
    return {"membership_id": target.id, "home_room_id": target.home_room_id, "home_label": room_label(database, room)}
