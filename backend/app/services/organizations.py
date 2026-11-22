import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db.enums import ADMIN_ROLES, MANAGEMENT_ROLES, MembershipRole, MembershipStatus
from app.db.models import AuditLog, Organization, OrganizationMembership, User
from app.schemas.organization import OrganizationCreateRequest


class OrganizationNotFound(Exception):
    pass


class OrganizationForbidden(Exception):
    pass


class OrganizationConflict(Exception):
    pass


def organization_slug(name: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", name)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise ValueError("Organization name must contain letters or numbers")
    return slug[:80].rstrip("-")


def create_organization(
    database: Session,
    current_user: User,
    request: OrganizationCreateRequest,
) -> Organization:
    is_manager = database.scalar(
        select(OrganizationMembership.id)
        .join(Organization)
        .where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.role.in_(ADMIN_ROLES),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
        )
        .with_for_update()
        .limit(1)
    )
    if not current_user.is_platform_admin and is_manager is None:
        raise OrganizationForbidden

    slug = request.slug if request.slug is not None else organization_slug(request.name)
    try:
        existing = database.scalar(
            select(Organization.id).where(Organization.slug == slug)
        )
        if existing is not None:
            raise OrganizationConflict
        organization = Organization(
            name=request.name,
            slug=slug,
            organization_type=request.organization_type,
        )
        database.add(organization)
        database.flush()
        database.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=current_user.id,
                role=MembershipRole.OWNER,
                status=MembershipStatus.ACTIVE,
            )
        )
        database.flush()
        database.commit()
        return organization
    except IntegrityError as exc:
        database.rollback()
        raise OrganizationConflict from exc
    except Exception:
        database.rollback()
        raise


def _action_for_roles(allowed_roles: frozenset[MembershipRole] | None):
    """Map the legacy role-set arguments onto a central authorization action."""
    from app.core.authz import Action

    if allowed_roles is None:
        return Action.VIEW_ORGANIZATION
    roles = frozenset(allowed_roles)
    if roles <= ADMIN_ROLES or roles == frozenset({MembershipRole.ORGANIZATION_ADMIN}):
        return Action.EDIT_SETTINGS
    if roles <= MANAGEMENT_ROLES:
        return Action.MANAGE_OPERATIONS
    return Action.VIEW_ORGANIZATION


def get_accessible_organization(
    database: Session,
    current_user: User,
    organization_id: int,
    *,
    allowed_roles: frozenset[MembershipRole] | None = None,
    action=None,
    platform_admin_allowed: bool = False,
    for_update: bool = False,
) -> Organization:
    """Load an organization after a central :func:`app.core.authz.authorize` check.

    ``platform_admin_allowed`` only means "Harbour HQ may read this
    organization's metadata" (the HQ console); it never grants tenant access.
    """
    from app.core.authz import (
        Action,
        AuthorizationForbidden,
        AuthorizationNotFound,
        authorize,
    )

    chosen = action or _action_for_roles(allowed_roles)
    if platform_admin_allowed and current_user.is_platform_admin:
        chosen = Action.HQ_CONSOLE
    try:
        context = authorize(
            database, current_user, organization_id, chosen, for_update=for_update
        )
    except AuthorizationNotFound:
        raise OrganizationNotFound from None
    except AuthorizationForbidden:
        raise OrganizationForbidden from None
    assert context.organization is not None
    return context.organization


def active_manager_count(database: Session, organization_id: int) -> int:
    return int(
        database.scalar(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == MembershipRole.MANAGER,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
        )
        or 0
    )


def active_admin_count(database: Session, organization_id: int) -> int:
    return int(
        database.scalar(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role.in_(ADMIN_ROLES),
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
        )
        or 0
    )


def _lock_organization(database: Session, organization_id: int) -> None:
    organization_id_found = database.scalar(
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    if organization_id_found is None:
        raise OrganizationNotFound


def get_membership(
    database: Session,
    organization_id: int,
    membership_id: int,
) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    if membership is None:
        raise OrganizationNotFound
    return membership


def set_membership_role(
    database: Session,
    membership: OrganizationMembership,
    current_user: User,
    role: MembershipRole,
) -> OrganizationMembership:
    # The owner seat only changes hands through an ownership transfer.
    if MembershipRole.OWNER in (membership.role, role) and membership.role != role:
        raise OrganizationForbidden
    if (
        membership.role == MembershipRole.MANAGER
        and membership.status == MembershipStatus.ACTIVE
        and role != MembershipRole.MANAGER
    ):
        _lock_organization(database, membership.organization_id)
        if active_manager_count(database, membership.organization_id) <= 1:
            raise OrganizationConflict
    if (
        membership.role in ADMIN_ROLES
        and membership.status == MembershipStatus.ACTIVE
        and role not in ADMIN_ROLES
    ):
        _lock_organization(database, membership.organization_id)
        if active_admin_count(database, membership.organization_id) <= 1:
            raise OrganizationConflict
    if membership.user_id == current_user.id and membership.role != role:
        raise OrganizationForbidden
    previous_role = membership.role
    membership.role = role
    if role not in ADMIN_ROLES:
        membership.is_backup_owner = False
    database.add(
        AuditLog(
            organization_id=membership.organization_id,
            actor_user_id=current_user.id,
            action="MEMBERSHIP_ROLE_CHANGED",
            entity_type="ORGANIZATION_MEMBERSHIP",
            entity_id=str(membership.id),
            details={"from": previous_role.value, "to": role.value},
        )
    )
    database.commit()
    database.refresh(membership)
    return membership


def set_membership_status(
    database: Session,
    membership: OrganizationMembership,
    current_user: User,
    status: MembershipStatus,
) -> OrganizationMembership:
    # The owner can never be deactivated; ownership must be transferred first.
    if membership.role == MembershipRole.OWNER and status != MembershipStatus.ACTIVE:
        raise OrganizationConflict
    if (
        membership.status == MembershipStatus.ACTIVE
        and status == MembershipStatus.INACTIVE
        and membership.role == MembershipRole.MANAGER
    ):
        _lock_organization(database, membership.organization_id)
        if active_manager_count(database, membership.organization_id) <= 1:
            raise OrganizationConflict
    if (
        membership.status == MembershipStatus.ACTIVE
        and status == MembershipStatus.INACTIVE
        and membership.role in ADMIN_ROLES
    ):
        _lock_organization(database, membership.organization_id)
        if active_admin_count(database, membership.organization_id) <= 1:
            raise OrganizationConflict
    if membership.user_id == current_user.id and membership.status != status:
        raise OrganizationForbidden
    membership.status = status
    if status != MembershipStatus.ACTIVE:
        membership.is_backup_owner = False
        # v2 stage 3: a leaver's open jobs go back to the unassigned queue.
        from app.services.scopes import release_jobs_outside

        release_jobs_outside(
            database, membership, None, current_user, "Moved to the unassigned queue: member deactivated"
        )
    database.add(
        AuditLog(
            organization_id=membership.organization_id,
            actor_user_id=current_user.id,
            action=(
                "MEMBERSHIP_ACTIVATED"
                if status == MembershipStatus.ACTIVE
                else "MEMBERSHIP_DEACTIVATED"
            ),
            entity_type="ORGANIZATION_MEMBERSHIP",
            entity_id=str(membership.id),
            details={"role": membership.role.value},
        )
    )
    database.commit()
    database.refresh(membership)
    return membership


def organization_counts(
    database: Session, organization_id: int
) -> tuple[int, int]:
    member_count = int(
        database.scalar(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == organization_id
            )
        )
        or 0
    )
    return member_count, active_manager_count(database, organization_id)


def organization_response_data(
    database: Session, organization: Organization
) -> dict[str, object]:
    member_count, manager_count = organization_counts(database, organization.id)
    return {
        "id": organization.id,
        "name": organization.name,
        "slug": organization.slug,
        "organization_type": organization.organization_type,
        "is_active": organization.is_active,
        "settings": organization.settings,
        "member_count": member_count,
        "active_manager_count": manager_count,
        "created_at": organization.created_at,
        "updated_at": organization.updated_at,
    }
