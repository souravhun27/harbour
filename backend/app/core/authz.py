"""Central authorization for Harbour (v2).

Every organization-level and HQ permission decision goes through
:func:`authorize`. Endpoints declare the *action* they need (via
:func:`require_action`) instead of hand-writing role checks, and the single
``ROLE_POLICY`` table below says which roles may perform each action.

Rules encoded here:

* Powers nest: OWNER ⊇ co-admin (stored as ORGANIZATION_ADMIN) ⊇ MANAGER.
* Owner-only actions (billing, export, deletion, ownership transfer, backup
  owner, support grants) are never granted to anyone else.
* Harbour HQ (``is_platform_admin``) is on the far side of a privacy wall: it
  gets HQ actions only and never tenant actions by virtue of being HQ. Tenant
  data is reachable only through ``HQ_SUPPORT_VIEW`` while the organization's
  owner has an active, unexpired support grant open.
* HQ actions also need an HQ session: a token issued by the /hq sign-in after
  the authenticator code was checked (``settings.hq_two_factor_required``).
* An organization pending deletion stays reachable for its owner only (to
  export data or cancel the deletion).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.db.enums import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    OWNER_ROLES,
    MembershipRole,
    MembershipStatus,
)
from app.db.models import Organization, OrganizationMembership, SupportAccessGrant, User
from app.db.session import get_db


class Action(str, Enum):
    # --- tenant actions (decided by membership role) -----------------------
    VIEW_ORGANIZATION = "organization.view"
    MANAGE_OPERATIONS = "operations.manage"
    VIEW_MEMBERS = "members.view"
    INVITE_MEMBERS = "members.invite"  # staff and residents
    INVITE_MANAGERS = "members.invite_managers"  # managers and co-admins
    MANAGE_MEMBERS = "members.manage"  # role and status changes
    EDIT_SETTINGS = "organization.settings"
    ADMIN_CENTER = "organization.admin_center"
    MANAGE_ADMINS = "organization.admins"
    VIEW_SUPPORT_LOG = "support.log"
    VIEW_POSITIONS = "positions.view"  # v2 stage 2
    ASSIGN_POSITIONS = "positions.assign"  # finer rules in app.services.positions
    ASSIGN_SCOPES = "scopes.assign"  # v2 stage 3; finer rules in app.services.scopes
    VIEW_TEAMS = "teams.view"  # v2 stage 4
    MANAGE_TEAMS = "teams.manage"  # create teams and routing rules
    MANAGE_TEAM_MEMBERS = "teams.members"  # finer rules in app.services.teams
    MANAGE_JOIN_CODES = "joining.codes"  # v2 joining; finer area rules in app.services.joining
    REVIEW_JOIN_REQUESTS = "joining.review"
    SET_HOME_ROOM = "members.home"  # link a resident to their flat
    # --- owner-only actions ------------------------------------------------
    BILLING = "owner.billing"
    EXPORT_WORKSPACE = "owner.export"
    DELETE_WORKSPACE = "owner.delete"
    TRANSFER_OWNERSHIP = "owner.transfer"
    MANAGE_BACKUP_OWNER = "owner.backup"
    GRANT_SUPPORT_ACCESS = "support.grant"
    # --- Harbour HQ actions ------------------------------------------------
    HQ_CONSOLE = "hq.console"
    HQ_SUPPORT_VIEW = "hq.support_view"


ALL_MEMBER_ROLES = frozenset(MembershipRole)

ROLE_POLICY: dict[Action, frozenset[MembershipRole]] = {
    Action.VIEW_ORGANIZATION: ALL_MEMBER_ROLES,
    Action.MANAGE_OPERATIONS: MANAGEMENT_ROLES,
    Action.VIEW_MEMBERS: MANAGEMENT_ROLES,
    Action.INVITE_MEMBERS: MANAGEMENT_ROLES,
    Action.INVITE_MANAGERS: ADMIN_ROLES,
    Action.MANAGE_MEMBERS: ADMIN_ROLES,
    Action.EDIT_SETTINGS: ADMIN_ROLES,
    Action.ADMIN_CENTER: ADMIN_ROLES,
    Action.MANAGE_ADMINS: ADMIN_ROLES,
    Action.VIEW_SUPPORT_LOG: ADMIN_ROLES,
    Action.VIEW_POSITIONS: MANAGEMENT_ROLES,
    Action.ASSIGN_POSITIONS: MANAGEMENT_ROLES,
    Action.ASSIGN_SCOPES: MANAGEMENT_ROLES,
    Action.VIEW_TEAMS: MANAGEMENT_ROLES,
    Action.MANAGE_TEAMS: ADMIN_ROLES,
    Action.MANAGE_TEAM_MEMBERS: MANAGEMENT_ROLES,
    Action.MANAGE_JOIN_CODES: MANAGEMENT_ROLES,
    Action.REVIEW_JOIN_REQUESTS: MANAGEMENT_ROLES,
    Action.SET_HOME_ROOM: MANAGEMENT_ROLES,
    Action.BILLING: OWNER_ROLES,
    Action.EXPORT_WORKSPACE: OWNER_ROLES,
    Action.DELETE_WORKSPACE: OWNER_ROLES,
    Action.TRANSFER_OWNERSHIP: OWNER_ROLES,
    Action.MANAGE_BACKUP_OWNER: OWNER_ROLES,
    Action.GRANT_SUPPORT_ACCESS: OWNER_ROLES,
}

# Days a workspace pending deletion can still be restored by its owner.
DELETION_GRACE_DAYS = 30

HQ_ACTIONS = frozenset({Action.HQ_CONSOLE, Action.HQ_SUPPORT_VIEW})
# Actions an owner may still perform while the workspace is pending deletion.
PENDING_DELETION_ACTIONS = frozenset(
    {Action.EXPORT_WORKSPACE, Action.DELETE_WORKSPACE, Action.VIEW_ORGANIZATION}
)


class AuthorizationNotFound(Exception):
    """The organization does not exist or the caller may not know it does."""


class AuthorizationForbidden(Exception):
    """The caller is known to the organization but lacks the permission."""


@dataclass(frozen=True)
class AccessContext:
    user: User
    organization: Organization | None
    membership: OrganizationMembership | None
    support_grant: SupportAccessGrant | None = None

    @property
    def role(self) -> MembershipRole | None:
        return self.membership.role if self.membership is not None else None

    @property
    def permissions(self) -> frozenset:
        """The caller's position permissions in this organization (v2 stage 2)."""
        if self.membership is None or self.organization is None:
            return frozenset()
        from app.core.positions import permissions_of, template_for

        return permissions_of(
            template_for(self.organization), self.membership.role, self.membership.position_key
        )


def role_allows(role: MembershipRole | str | None, action: Action) -> bool:
    if role is None:
        return False
    try:
        return MembershipRole(role) in ROLE_POLICY.get(action, frozenset())
    except ValueError:
        return False


def active_support_grant(
    database: Session, organization_id: int, *, now: datetime | None = None
) -> SupportAccessGrant | None:
    moment = now or datetime.now(UTC)
    return database.scalar(
        select(SupportAccessGrant)
        .where(
            SupportAccessGrant.organization_id == organization_id,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > moment,
        )
        .order_by(SupportAccessGrant.expires_at.desc())
        .limit(1)
    )


def authorize(
    database: Session,
    user: User,
    organization_id: int | None,
    action: Action,
    *,
    for_update: bool = False,
) -> AccessContext:
    """Return the caller's access context for ``action`` or raise.

    Raises :class:`AuthorizationNotFound` (→ 404) when the organization does
    not exist or the caller has no relationship to it, and
    :class:`AuthorizationForbidden` (→ 403) when they do but lack permission.
    """
    if action in HQ_ACTIONS:
        if not getattr(user, "is_platform_admin", False):
            raise AuthorizationForbidden
        # HQ only works from a session opened at /hq with the second step
        # (authenticator code); a normal sign-in never reaches the console.
        if settings.hq_two_factor_required and not getattr(user, "hq_session", False):
            raise AuthorizationForbidden
        if action == Action.HQ_CONSOLE:
            organization = (
                database.get(Organization, organization_id) if organization_id is not None else None
            )
            if organization_id is not None and organization is None:
                raise AuthorizationNotFound
            return AccessContext(user=user, organization=organization, membership=None)
        organization = database.get(Organization, organization_id) if organization_id else None
        if organization is None:
            raise AuthorizationNotFound
        grant = active_support_grant(database, organization.id)
        if grant is None:
            raise AuthorizationForbidden
        return AccessContext(user=user, organization=organization, membership=None, support_grant=grant)

    if organization_id is None:
        raise AuthorizationNotFound
    statement = select(Organization).where(Organization.id == organization_id)
    if for_update:
        statement = statement.with_for_update()
    organization = database.scalar(statement)
    if organization is None or organization.deleted_at is not None:
        raise AuthorizationNotFound
    if organization.deletion_requested_at is not None:
        requested = organization.deletion_requested_at
        if requested.tzinfo is None:
            requested = requested.replace(tzinfo=UTC)
        if requested + timedelta(days=DELETION_GRACE_DAYS) <= datetime.now(UTC):
            raise AuthorizationNotFound
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    if membership is None:
        raise AuthorizationNotFound
    if not organization.is_active:
        pending_deletion = organization.deletion_requested_at is not None
        if not (
            pending_deletion
            and membership.role in OWNER_ROLES
            and action in PENDING_DELETION_ACTIONS
        ):
            raise AuthorizationNotFound
    if not role_allows(membership.role, action):
        raise AuthorizationForbidden
    return AccessContext(user=user, organization=organization, membership=membership)


def expand_roles(roles) -> frozenset[MembershipRole]:
    """Legacy role sets name ORGANIZATION_ADMIN; the owner always outranks it."""
    expanded = frozenset(MembershipRole(role) for role in roles)
    if MembershipRole.ORGANIZATION_ADMIN in expanded:
        expanded |= OWNER_ROLES
    return expanded


def authorize_roles(
    database: Session,
    user: User,
    organization_id: int | None,
    roles,
) -> AccessContext:
    """Role-set form of :func:`authorize` for endpoints whose rule is "exactly
    these roles" (e.g. resident-only or staff-only views). Same organization,
    membership and HQ-wall rules; raises :class:`AuthorizationForbidden` when
    the caller's role is not in ``roles``.
    """
    context = authorize(database, user, organization_id, Action.VIEW_ORGANIZATION)
    if context.organization is None or not context.organization.is_active:
        raise AuthorizationNotFound
    if context.role not in expand_roles(roles):
        raise AuthorizationForbidden
    return context


def http_error(error: Exception) -> HTTPException:
    if isinstance(error, AuthorizationNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")


def authorize_or_http(
    database: Session,
    user: User,
    organization_id: int | None,
    action: Action,
    *,
    for_update: bool = False,
) -> AccessContext:
    try:
        return authorize(database, user, organization_id, action, for_update=for_update)
    except (AuthorizationNotFound, AuthorizationForbidden) as error:
        raise http_error(error) from None


def require_action(action: Action):
    """FastAPI dependency: authorize ``action`` for the path's organization_id."""

    def dependency(
        request: Request,
        current_user: User = Depends(get_current_user),
        database: Session = Depends(get_db),
    ) -> AccessContext:
        raw = request.path_params.get("organization_id")
        organization_id: int | None
        if raw is None:
            organization_id = None
        else:
            try:
                organization_id = int(raw)
            except (TypeError, ValueError):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found") from None
        return authorize_or_http(database, current_user, organization_id, action)

    dependency.__name__ = f"require_{action.name.lower()}"
    return dependency
