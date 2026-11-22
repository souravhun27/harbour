import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.security import hash_password
from app.db.enums import InvitationStatus, MembershipRole, MembershipStatus
from app.db.models import (
    AuditLog,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from app.schemas.invitations import INVITABLE_ROLES


class InvitationNotFound(Exception):
    pass


class InvitationForbidden(Exception):
    pass


class InvitationConflict(Exception):
    def __init__(self, message: str = "The invitation conflicts with existing data") -> None:
        super().__init__(message)
        self.message = message


class InvitationUnavailable(Exception):
    def __init__(self, status: InvitationStatus) -> None:
        super().__init__(status.value)
        self.status = status


class InvitationInvalid(Exception):
    """The invite's extra details (area, team, flat) don't fit the role or place."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def effective_status(invitation: OrganizationInvitation, now: datetime | None = None) -> InvitationStatus:
    if (
        invitation.status == InvitationStatus.PENDING
        and invitation.expires_at <= (now or _now())
    ):
        return InvitationStatus.EXPIRED
    return invitation.status


def invite_path(token: str) -> str:
    return f"/invite/{token}"


def invite_url(token: str) -> str:
    return f"{settings.public_app_base_url}{invite_path(token)}"


def _manager_membership(
    database: Session, organization_id: int, user: User
) -> OrganizationMembership | None:
    """Who may run invitations: decided by the central authorize() check.

    v2: Harbour HQ has no bypass; owners, co-admins and managers only.
    """
    from app.core.authz import (
        Action,
        AuthorizationForbidden,
        AuthorizationNotFound,
        authorize,
    )

    try:
        context = authorize(database, user, organization_id, Action.INVITE_MEMBERS)
    except AuthorizationNotFound:
        raise InvitationNotFound from None
    except AuthorizationForbidden:
        raise InvitationForbidden from None
    return context.membership


def _check_invitation_position(
    database: Session,
    organization_id: int,
    actor_membership: OrganizationMembership | None,
    role: MembershipRole,
    position_key: str,
) -> str:
    """v2: the invited position must exist, sit on ``role`` and not exceed the inviter."""
    from app.core.positions import template_for
    from app.services.positions import PositionInvalid, validate_assignable

    organization = database.get(Organization, organization_id)
    if organization is None or actor_membership is None:
        raise InvitationNotFound
    try:
        position = validate_assignable(template_for(organization), actor_membership, organization, position_key)
    except PositionInvalid as error:
        raise InvitationForbidden(error.message) from None
    if position.base_role != role:
        raise InvitationForbidden(f"{position.label} is not a {role.value.lower()} position")
    return position.key


def _check_invitation_extras(
    database: Session,
    organization_id: int,
    actor_membership: OrganizationMembership | None,
    role: MembershipRole,
    *,
    area: dict | None,
    team_id: int | None,
    room_id: int | None,
) -> dict:
    """v2 joining: validate what the new member gets on acceptance.

    * area: managers and staff only, never wider than the inviter's own area. A
      manager who covers only part of the organization and gives no area passes
      on their own area (an invite can't give more than the inviter has).
    * team: staff only; an open team of this organization.
    * room (home flat): residents only; a room of this organization inside the
      inviter's area.
    """
    from app.core.scopes import SCOPED_ROLES, floor_buildings, scope_for
    from app.db.models import Room, Team
    from app.services.scopes import ScopeInvalid, requested_scope

    if actor_membership is None:
        raise InvitationNotFound
    actor_scope = scope_for(database, actor_membership)
    result: dict = {"area": None, "team_id": None, "room_id": None}
    if area is not None:
        if role not in SCOPED_ROLES:
            raise InvitationInvalid("Only managers and staff have a working area")
        try:
            wanted = requested_scope(
                database,
                organization_id,
                bool(area.get("whole_organization")),
                bool(area.get("common_areas")),
                list(area.get("building_ids") or []),
                list(area.get("floor_ids") or []),
            )
        except ScopeInvalid as error:
            raise InvitationInvalid(error.message) from None
        if not actor_scope.includes(wanted, floor_buildings(database, organization_id)):
            raise InvitationForbidden("You can't give an area outside your own")
        result["area"] = wanted.as_dict()
    elif role in SCOPED_ROLES and not actor_scope.whole_organization:
        result["area"] = actor_scope.as_dict()
    if team_id is not None:
        if role != MembershipRole.STAFF:
            raise InvitationInvalid("Only staff join teams")
        team = database.get(Team, team_id)
        if team is None or team.organization_id != organization_id or not team.is_active:
            raise InvitationInvalid("Choose an open team of this workspace")
        result["team_id"] = team.id
    if room_id is not None:
        if role != MembershipRole.RESIDENT:
            raise InvitationInvalid("Only residents are linked to a flat")
        room = database.get(Room, room_id)
        if room is None or room.organization_id != organization_id or not room.is_active:
            raise InvitationInvalid("Choose a flat or room of this workspace")
        if not actor_scope.covers_room(room):
            raise InvitationForbidden("This flat is outside your area")
        result["room_id"] = room.id
    return result


def apply_invitation_extras(
    database: Session, invitation: OrganizationInvitation, membership: OrganizationMembership
) -> None:
    """Give the accepted member the area, team and flat chosen in the invite."""
    from app.core.scopes import SCOPED_ROLES
    from app.db.models import Room, Team, TeamMember
    from app.services.scopes import scope_from_dict, write_scope_rows

    if membership.role in SCOPED_ROLES:
        scope = scope_from_dict(invitation.area)
        if scope is not None:
            write_scope_rows(database, membership.organization_id, membership.id, scope)
    if membership.role == MembershipRole.STAFF and invitation.team_id is not None:
        team = database.get(Team, invitation.team_id)
        if team is not None and team.is_active and team.organization_id == membership.organization_id:
            exists = database.scalar(
                select(TeamMember.id).where(TeamMember.team_id == team.id, TeamMember.membership_id == membership.id)
            )
            if exists is None:
                database.add(TeamMember(organization_id=team.organization_id, team_id=team.id, membership_id=membership.id))
    if membership.role == MembershipRole.RESIDENT and invitation.room_id is not None:
        room = database.get(Room, invitation.room_id)
        if room is not None and room.is_active and room.organization_id == membership.organization_id:
            membership.home_room_id = room.id
    database.flush()


def _audit(
    database: Session,
    organization_id: int,
    actor_id: int,
    action: str,
    invitation: OrganizationInvitation,
    **details: object,
) -> None:
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_id,
            action=action,
            entity_type="ORGANIZATION_INVITATION",
            entity_id=str(invitation.id),
            details={"role": invitation.role.value, **details},
        )
    )


def _get_for_org(
    database: Session, organization_id: int, invitation_id: int
) -> OrganizationInvitation:
    invitation = database.scalar(
        select(OrganizationInvitation)
        .options(selectinload(OrganizationInvitation.invited_by))
        .where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
    )
    if invitation is None:
        raise InvitationNotFound
    return invitation


def _clear_stale_pending(
    database: Session, organization_id: int, email: str
) -> None:
    pending = database.scalar(
        select(OrganizationInvitation).where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.email == email,
            OrganizationInvitation.status == InvitationStatus.PENDING,
        )
    )
    if pending is None:
        return
    if effective_status(pending) == InvitationStatus.PENDING:
        raise InvitationConflict(
            "A pending invitation already exists for this email. Revoke or resend it instead."
        )
    pending.status = InvitationStatus.EXPIRED
    database.flush()


def _new_invitation(
    database: Session,
    organization_id: int,
    manager: User,
    email: str,
    role: MembershipRole,
    position_key: str | None = None,
) -> tuple[OrganizationInvitation, str]:
    token = secrets.token_urlsafe(32)
    invitation = OrganizationInvitation(
        organization_id=organization_id,
        email=email,
        role=role,
        position_key=position_key,
        status=InvitationStatus.PENDING,
        token_hash=hash_token(token),
        invited_by_user_id=manager.id,
        expires_at=_now() + timedelta(days=settings.invitation_expire_days),
    )
    database.add(invitation)
    database.flush()
    invitation.invited_by = manager
    return invitation, token


def create_invitation(
    database: Session,
    organization_id: int,
    manager: User,
    email: str,
    role: MembershipRole,
    *,
    position_key: str | None = None,
    full_name: str | None = None,
    area: dict | None = None,
    team_id: int | None = None,
    room_id: int | None = None,
) -> tuple[OrganizationInvitation, str]:
    if role not in INVITABLE_ROLES:
        raise InvitationForbidden
    try:
        from app.core.authz import Action, role_allows

        actor_membership = _manager_membership(database, organization_id, manager)
        if role in (MembershipRole.ORGANIZATION_ADMIN, MembershipRole.MANAGER) and not role_allows(
            actor_membership.role if actor_membership else None, Action.INVITE_MANAGERS
        ):
            raise InvitationForbidden("Managers cannot send administrator invitations")
        if position_key is not None:
            position_key = _check_invitation_position(
                database, organization_id, actor_membership, role, position_key
            )
        extras = _check_invitation_extras(
            database, organization_id, actor_membership, role, area=area, team_id=team_id, room_id=room_id
        )
        existing_member = database.scalar(
            select(OrganizationMembership.id)
            .join(User)
            .where(
                OrganizationMembership.organization_id == organization_id,
                func.lower(User.email) == email,
            )
        )
        if existing_member is not None:
            raise InvitationConflict("This person is already a member of the organization.")
        _clear_stale_pending(database, organization_id, email)
        invitation, token = _new_invitation(
            database, organization_id, manager, email, role, position_key
        )
        invitation.full_name = (full_name or "").strip() or None
        invitation.area = extras["area"]
        invitation.team_id = extras["team_id"]
        invitation.room_id = extras["room_id"]
        database.flush()
        _audit(database, organization_id, manager.id, "INVITATION_CREATED", invitation)
        database.commit()

        org = database.get(Organization, organization_id)
        org_name = org.name if org else "Organization"
        from app.services.email import deliver_invitation_email

        # Request-local (not stored): tells the inviter whether the email went out.
        invitation.email_delivery = deliver_invitation_email(
            recipient_email=email,
            org_name=org_name,
            role=role.value,
            invite_url=invite_url(token),
            invited_by_name=manager.full_name,
        )

        return invitation, token
    except IntegrityError as exc:
        database.rollback()
        raise InvitationConflict(
            "A pending invitation already exists for this email. Revoke or resend it instead."
        ) from exc
    except Exception:
        database.rollback()
        raise


def list_invitations(
    database: Session,
    organization_id: int,
    manager: User,
    *,
    status: InvitationStatus | None,
    search: str | None,
    page: int,
    page_size: int,
) -> tuple[list[OrganizationInvitation], int]:
    _manager_membership(database, organization_id, manager)
    now = _now()
    conditions = [OrganizationInvitation.organization_id == organization_id]
    if status == InvitationStatus.PENDING:
        conditions += [
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > now,
        ]
    elif status == InvitationStatus.EXPIRED:
        conditions.append(
            or_(
                OrganizationInvitation.status == InvitationStatus.EXPIRED,
                (OrganizationInvitation.status == InvitationStatus.PENDING)
                & (OrganizationInvitation.expires_at <= now),
            )
        )
    elif status is not None:
        conditions.append(OrganizationInvitation.status == status)
    if search:
        escaped = search.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append(OrganizationInvitation.email.like(f"%{escaped}%", escape="\\"))
    total = int(
        database.scalar(select(func.count(OrganizationInvitation.id)).where(*conditions))
        or 0
    )
    rows = database.scalars(
        select(OrganizationInvitation)
        .options(selectinload(OrganizationInvitation.invited_by))
        .where(*conditions)
        .order_by(OrganizationInvitation.created_at.desc(), OrganizationInvitation.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def _revoke(
    database: Session,
    invitation: OrganizationInvitation,
    manager: User,
) -> None:
    result = database.execute(
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == invitation.id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
        )
        .values(
            status=InvitationStatus.REVOKED,
            revoked_at=_now(),
            revoked_by_user_id=manager.id,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise InvitationConflict("Only pending invitations can be changed.")
    database.refresh(invitation)


def revoke_invitation(
    database: Session, organization_id: int, manager: User, invitation_id: int
) -> OrganizationInvitation:
    try:
        _manager_membership(database, organization_id, manager)
        invitation = _get_for_org(database, organization_id, invitation_id)
        if effective_status(invitation) != InvitationStatus.PENDING:
            raise InvitationConflict("Only pending invitations can be revoked.")
        _revoke(database, invitation, manager)
        _audit(database, organization_id, manager.id, "INVITATION_REVOKED", invitation)
        database.commit()
        return invitation
    except Exception:
        database.rollback()
        raise


def resend_invitation(
    database: Session, organization_id: int, manager: User, invitation_id: int
) -> tuple[OrganizationInvitation, str]:
    try:
        _manager_membership(database, organization_id, manager)
        old = _get_for_org(database, organization_id, invitation_id)
        if old.status != InvitationStatus.PENDING and old.status != InvitationStatus.EXPIRED:
            raise InvitationConflict("Only pending or expired invitations can be resent.")
        email, role, position_key = old.email, old.role, old.position_key
        if old.status == InvitationStatus.PENDING:
            _revoke(database, old, manager)
            _audit(database, organization_id, manager.id, "INVITATION_REVOKED", old, reason="replaced")
        existing_member = database.scalar(
            select(OrganizationMembership.id)
            .join(User)
            .where(
                OrganizationMembership.organization_id == organization_id,
                func.lower(User.email) == email,
            )
        )
        if existing_member is not None:
            raise InvitationConflict("This person is already a member of the organization.")
        invitation, token = _new_invitation(database, organization_id, manager, email, role, position_key)
        invitation.full_name, invitation.area = old.full_name, old.area
        invitation.team_id, invitation.room_id = old.team_id, old.room_id
        _audit(
            database,
            organization_id,
            manager.id,
            "INVITATION_CREATED",
            invitation,
            replaces=old.id,
        )
        database.commit()

        org = database.get(Organization, organization_id)
        org_name = org.name if org else "Organization"
        from app.services.email import deliver_invitation_email

        # Request-local (not stored): tells the inviter whether the email went out.
        invitation.email_delivery = deliver_invitation_email(
            recipient_email=email,
            org_name=org_name,
            role=role.value,
            invite_url=invite_url(token),
            invited_by_name=manager.full_name,
        )

        return invitation, token
    except IntegrityError as exc:
        database.rollback()
        raise InvitationConflict from exc
    except Exception:
        database.rollback()
        raise


def lookup_by_token(database: Session, token: str) -> OrganizationInvitation | None:
    return database.scalar(
        select(OrganizationInvitation)
        .options(selectinload(OrganizationInvitation.organization))
        .where(OrganizationInvitation.token_hash == hash_token(token))
    )


def preview_invitation(
    database: Session, token: str
) -> tuple[OrganizationInvitation, InvitationStatus, bool]:
    invitation = lookup_by_token(database, token)
    if invitation is None:
        raise InvitationNotFound
    state = effective_status(invitation)
    account_exists = (
        database.scalar(select(User.id).where(func.lower(User.email) == invitation.email))
        is not None
    )
    return invitation, state, account_exists


def _claim(database: Session, invitation: OrganizationInvitation, now: datetime) -> None:
    """Atomically move PENDING to ACCEPTED so only one acceptance can win."""
    result = database.execute(
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == invitation.id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > now,
        )
        .values(status=InvitationStatus.ACCEPTED, accepted_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise InvitationUnavailable(InvitationStatus.ACCEPTED)


def _require_acceptable(invitation: OrganizationInvitation | None) -> OrganizationInvitation:
    if invitation is None:
        raise InvitationNotFound
    state = effective_status(invitation)
    if state != InvitationStatus.PENDING:
        raise InvitationUnavailable(state)
    if not invitation.organization.is_active:
        raise InvitationUnavailable(InvitationStatus.REVOKED)
    return invitation


def _finish_acceptance(
    database: Session,
    invitation: OrganizationInvitation,
    user: User,
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization_id=invitation.organization_id,
        user_id=user.id,
        role=invitation.role,
        status=MembershipStatus.ACTIVE,
        position_key=invitation.position_key,
    )
    database.add(membership)
    database.flush()
    apply_invitation_extras(database, invitation, membership)
    database.execute(
        update(OrganizationInvitation)
        .where(OrganizationInvitation.id == invitation.id)
        .values(accepted_user_id=user.id)
        .execution_options(synchronize_session=False)
    )
    _audit(database, invitation.organization_id, user.id, "INVITATION_ACCEPTED", invitation)
    return membership


def accept_as_new_user(
    database: Session, token: str, full_name: str, password: str
) -> tuple[OrganizationInvitation, OrganizationMembership]:
    password_hash = hash_password(password)
    try:
        invitation = _require_acceptable(lookup_by_token(database, token))
        existing = database.scalar(
            select(User.id).where(func.lower(User.email) == invitation.email)
        )
        if existing is not None:
            raise InvitationConflict("An account with this email already exists. Sign in to accept.")
        _claim(database, invitation, _now())
        user = User(email=invitation.email, password_hash=password_hash, full_name=full_name)
        database.add(user)
        database.flush()
        membership = _finish_acceptance(database, invitation, user)
        database.commit()
        return invitation, membership
    except IntegrityError as exc:
        database.rollback()
        raise InvitationConflict("This invitation could not be accepted.") from exc
    except Exception:
        database.rollback()
        raise


def accept_as_existing_user(
    database: Session, token: str, user: User
) -> tuple[OrganizationInvitation, OrganizationMembership]:
    try:
        invitation = _require_acceptable(lookup_by_token(database, token))
        if user.email.strip().lower() != invitation.email:
            raise InvitationForbidden
        existing = database.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == invitation.organization_id,
                OrganizationMembership.user_id == user.id,
            )
        )
        if existing is not None:
            if existing.role == MembershipRole.OWNER:
                raise InvitationConflict("You already own this organization.")
            if existing.role == invitation.role and existing.status == MembershipStatus.ACTIVE:
                raise InvitationConflict("You already have an active membership with this role in this organization.")
            existing.role = invitation.role
            existing.position_key = invitation.position_key
            existing.status = MembershipStatus.ACTIVE
            database.flush()
            apply_invitation_extras(database, invitation, existing)
            _claim(database, invitation, _now())
            _audit(database, invitation.organization_id, user.id, "INVITATION_ACCEPTED", invitation)
            database.commit()
            return invitation, existing
        _claim(database, invitation, _now())
        membership = _finish_acceptance(database, invitation, user)
        database.commit()
        return invitation, membership
    except IntegrityError as exc:
        database.rollback()
        raise InvitationConflict("This invitation could not be accepted.") from exc
    except Exception:
        database.rollback()
        raise


def list_member_directory(
    database: Session,
    organization_id: int,
    manager: User,
    *,
    search: str | None,
    role: MembershipRole | None,
    status: MembershipStatus | None,
    page: int,
    page_size: int,
) -> tuple[list[OrganizationMembership], int]:
    _manager_membership(database, organization_id, manager)
    conditions = [OrganizationMembership.organization_id == organization_id]
    if role is not None:
        conditions.append(OrganizationMembership.role == role)
    if status is not None:
        conditions.append(OrganizationMembership.status == status)
    if search and search.strip():
        escaped = search.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                func.lower(User.email).like(pattern, escape="\\"),
                func.lower(User.full_name).like(pattern, escape="\\"),
            )
        )
    base = select(OrganizationMembership).join(User).where(*conditions)
    total = int(
        database.scalar(
            select(func.count(OrganizationMembership.id)).join(User).where(*conditions)
        )
        or 0
    )
    rows = database.scalars(
        base.options(selectinload(OrganizationMembership.user))
        .order_by(func.lower(User.full_name), OrganizationMembership.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total
