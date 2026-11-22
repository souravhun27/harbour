"""Owner-only workspace powers (Harbour v2, Stage 1).

Every function here is called *after* the endpoint has passed the central
``authorize()`` check for the matching owner action, so these functions only
enforce the business rules (password confirmation, backup owner, etc.).

Rules:
* Exactly one owner per workspace (enforced by a partial unique index too).
* The owner seat changes hands only through :func:`transfer_ownership`.
* A backup owner (an active co-admin) is required before the owner can transfer
  ownership or delete the workspace; until then the UI shows a warning.
* Deleting a workspace is a 30-day soft delete that the owner can cancel.
* Support access for Harbour HQ is granted by the owner, is time-limited and
  every HQ view is logged where the owner and co-admins can read it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import verify_password
from app.db.base import Base
from app.db.enums import ADMIN_ROLES, MembershipRole, MembershipStatus
from app.db.models import (
    AuditLog,
    Organization,
    OrganizationMembership,
    SupportAccessEvent,
    SupportAccessGrant,
    User,
)

DELETION_GRACE_DAYS = 30
SUPPORT_DEFAULT_HOURS = 24
SUPPORT_MAX_HOURS = 72

# Columns never included in a workspace export.
_SECRET_COLUMNS = {"password_hash", "token_hash", "token", "secret", "token_version"}


class OwnerActionInvalid(Exception):
    """The request is understood but breaks an ownership rule (→ 409/422)."""

    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class OwnerTargetNotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _audit(
    database: Session,
    organization_id: int,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: Any,
    details: dict[str, Any] | None = None,
) -> None:
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details or {},
        )
    )


def _require_password(user: User, password: str | None) -> None:
    if not password or not verify_password(user.password_hash, password):
        raise OwnerActionInvalid("Your password is incorrect", status_code=403)


def _membership(database: Session, organization_id: int, membership_id: int) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == organization_id,
        )
    )
    if membership is None:
        raise OwnerTargetNotFound
    return membership


def backup_owner(database: Session, organization_id: int) -> OrganizationMembership | None:
    return database.scalar(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.is_backup_owner.is_(True),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role == MembershipRole.ORGANIZATION_ADMIN,
        )
    )


def _person(membership: OrganizationMembership | None) -> dict[str, Any] | None:
    if membership is None:
        return None
    return {
        "membership_id": membership.id,
        "user_id": membership.user_id,
        "full_name": membership.user.full_name,
        "email": membership.user.email,
        "role": membership.role.value,
    }


# --------------------------------------------------------------- overview
def owner_overview(database: Session, organization: Organization) -> dict[str, Any]:
    backup = backup_owner(database, organization.id)
    co_admins = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.organization_id == organization.id,
            OrganizationMembership.role == MembershipRole.ORGANIZATION_ADMIN,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
        .order_by(OrganizationMembership.id)
    ).all()
    warnings = []
    if backup is None:
        warnings.append(
            "No backup owner is set. Choose a co-admin as backup owner before you can "
            "transfer ownership or delete this workspace."
        )
    return {
        "organization_id": organization.id,
        "organization_name": organization.name,
        "backup_owner": _person(backup),
        "co_admins": [_person(m) for m in co_admins],
        "billing": billing_view(organization),
        "deletion": deletion_view(organization),
        "support_access": support_state(database, organization.id),
        "warnings": warnings,
    }


# --------------------------------------------------------------- billing
def billing_view(organization: Organization) -> dict[str, Any]:
    return {
        "plan": organization.plan,
        "subscription_status": organization.subscription_status.value
        if organization.subscription_status
        else None,
        "trial_ends_at": organization.trial_ends_at,
        "billing_contact_email": organization.billing_contact_email,
        "payments_enabled": False,  # placeholder until a payment provider is connected
    }


def update_billing(
    database: Session, organization: Organization, actor: User, billing_contact_email: str | None
) -> dict[str, Any]:
    previous = organization.billing_contact_email
    organization.billing_contact_email = billing_contact_email
    _audit(
        database, organization.id, actor, "BILLING_CONTACT_CHANGED", "ORGANIZATION", organization.id,
        {"changed": previous != billing_contact_email},
    )
    database.commit()
    return billing_view(organization)


# --------------------------------------------------------------- backup owner
def set_backup_owner(
    database: Session, organization: Organization, actor: User, membership_id: int
) -> dict[str, Any]:
    target = _membership(database, organization.id, membership_id)
    if target.role != MembershipRole.ORGANIZATION_ADMIN or target.status != MembershipStatus.ACTIVE:
        raise OwnerActionInvalid("The backup owner must be an active co-admin")
    current = backup_owner(database, organization.id)
    if current is not None and current.id != target.id:
        current.is_backup_owner = False
        database.flush()
    target.is_backup_owner = True
    _audit(database, organization.id, actor, "BACKUP_OWNER_SET", "ORGANIZATION_MEMBERSHIP", target.id)
    database.commit()
    return owner_overview(database, organization)


def clear_backup_owner(database: Session, organization: Organization, actor: User) -> dict[str, Any]:
    current = backup_owner(database, organization.id)
    if current is not None:
        current.is_backup_owner = False
        _audit(database, organization.id, actor, "BACKUP_OWNER_CLEARED", "ORGANIZATION_MEMBERSHIP", current.id)
        database.commit()
    return owner_overview(database, organization)


def _require_backup(database: Session, organization_id: int) -> OrganizationMembership:
    backup = backup_owner(database, organization_id)
    if backup is None:
        raise OwnerActionInvalid("Set a backup owner first")
    return backup


# --------------------------------------------------------------- transfer
def transfer_ownership(
    database: Session,
    organization: Organization,
    owner_membership: OrganizationMembership,
    actor: User,
    membership_id: int,
    password: str,
) -> dict[str, Any]:
    _require_password(actor, password)
    _require_backup(database, organization.id)
    target = _membership(database, organization.id, membership_id)
    if target.id == owner_membership.id:
        raise OwnerActionInvalid("You already own this workspace")
    if target.role != MembershipRole.ORGANIZATION_ADMIN or target.status != MembershipStatus.ACTIVE:
        raise OwnerActionInvalid("Ownership can only be transferred to an active co-admin")
    if not target.user.is_active:
        raise OwnerActionInvalid("That account is suspended")
    # Demote first so the one-owner unique index is never violated.
    owner_membership.role = MembershipRole.ORGANIZATION_ADMIN
    owner_membership.is_backup_owner = False
    database.flush()
    target.role = MembershipRole.OWNER
    target.is_backup_owner = False
    database.flush()
    _audit(
        database, organization.id, actor, "OWNERSHIP_TRANSFERRED", "ORGANIZATION", organization.id,
        {"from_membership_id": owner_membership.id, "to_membership_id": target.id},
    )
    database.commit()
    return {"organization_id": organization.id, "owner": _person(target), "previous_owner": _person(owner_membership)}


# --------------------------------------------------------------- export
def _row(obj: Any) -> dict[str, Any]:
    data = {}
    for column in sa_inspect(obj).mapper.column_attrs:
        if column.key in _SECRET_COLUMNS:
            continue
        value = getattr(obj, column.key)
        if isinstance(value, datetime):
            value = value.isoformat()
        elif hasattr(value, "value"):
            value = value.value
        elif isinstance(value, bytes):
            continue
        data[column.key] = value
    return data


def export_workspace(database: Session, organization: Organization, actor: User) -> dict[str, Any]:
    """Every row that belongs to this workspace, minus secrets, as JSON."""
    tables: dict[str, list[dict[str, Any]]] = {}
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        table = mapper.local_table
        if "organization_id" not in table.c or cls is Organization:
            continue
        rows = database.scalars(
            select(cls).where(table.c.organization_id == organization.id).order_by(*table.primary_key.columns)
        ).all()
        tables[table.name] = [_row(row) for row in rows]
    member_ids = {row["user_id"] for row in tables.get("organization_memberships", [])}
    users = database.scalars(select(User).where(User.id.in_(member_ids)).order_by(User.id)).all() if member_ids else []
    tables["users"] = [
        {"id": u.id, "email": u.email, "full_name": u.full_name, "is_active": u.is_active} for u in users
    ]
    _audit(database, organization.id, actor, "WORKSPACE_EXPORTED", "ORGANIZATION", organization.id)
    database.commit()
    return {
        "format": "harbour-workspace-export",
        "version": 1,
        "exported_at": _now().isoformat(),
        "organization": _row(organization),
        "tables": tables,
    }


# --------------------------------------------------------------- deletion
def deletion_view(organization: Organization) -> dict[str, Any]:
    requested = _aware(organization.deletion_requested_at)
    return {
        "requested_at": requested,
        "purge_after": requested + timedelta(days=DELETION_GRACE_DAYS) if requested else None,
        "grace_days": DELETION_GRACE_DAYS,
    }


def request_deletion(
    database: Session, organization: Organization, actor: User, confirm_name: str, password: str
) -> dict[str, Any]:
    _require_password(actor, password)
    if (confirm_name or "").strip() != organization.name:
        raise OwnerActionInvalid("Type the workspace name exactly to confirm", status_code=422)
    _require_backup(database, organization.id)
    if organization.deletion_requested_at is not None:
        raise OwnerActionInvalid("Deletion has already been requested")
    organization.deletion_requested_at = _now()
    organization.is_active = False
    _audit(database, organization.id, actor, "WORKSPACE_DELETION_REQUESTED", "ORGANIZATION", organization.id)
    database.commit()
    return deletion_view(organization)


def cancel_deletion(database: Session, organization: Organization, actor: User) -> dict[str, Any]:
    if organization.deletion_requested_at is None:
        raise OwnerActionInvalid("No deletion is pending")
    organization.deletion_requested_at = None
    organization.is_active = True
    _audit(database, organization.id, actor, "WORKSPACE_DELETION_CANCELLED", "ORGANIZATION", organization.id)
    database.commit()
    return deletion_view(organization)


def finalize_due_deletions(database: Session, *, now: datetime | None = None) -> int:
    """Mark workspaces whose 30-day grace period ended as deleted (soft)."""
    moment = now or _now()
    cutoff = moment - timedelta(days=DELETION_GRACE_DAYS)
    due = database.scalars(
        select(Organization).where(
            Organization.deletion_requested_at.is_not(None),
            Organization.deletion_requested_at <= cutoff,
            Organization.deleted_at.is_(None),
        )
    ).all()
    for organization in due:
        organization.deleted_at = moment
        organization.is_active = False
    if due:
        database.commit()
    return len(due)


# --------------------------------------------------------------- support access
def _grant_view(grant: SupportAccessGrant, now: datetime) -> dict[str, Any]:
    expires = _aware(grant.expires_at)
    revoked = _aware(grant.revoked_at)
    return {
        "id": grant.id,
        "reason": grant.reason,
        "created_at": _aware(grant.created_at),
        "expires_at": expires,
        "revoked_at": revoked,
        "active": revoked is None and expires is not None and expires > now,
    }


def support_state(database: Session, organization_id: int) -> dict[str, Any]:
    now = _now()
    grants = database.scalars(
        select(SupportAccessGrant)
        .where(SupportAccessGrant.organization_id == organization_id)
        .order_by(SupportAccessGrant.id.desc())
        .limit(20)
    ).all()
    views = [_grant_view(g, now) for g in grants]
    return {"active_grant": next((v for v in views if v["active"]), None), "grants": views}


def support_log(database: Session, organization_id: int) -> dict[str, Any]:
    events = database.scalars(
        select(SupportAccessEvent)
        .where(SupportAccessEvent.organization_id == organization_id)
        .order_by(SupportAccessEvent.id.desc())
        .limit(200)
    ).all()
    return {
        **support_state(database, organization_id),
        "events": [
            {
                "id": e.id,
                "grant_id": e.grant_id,
                "method": e.method,
                "path": e.path,
                "status_code": e.status_code,
                "created_at": _aware(e.created_at),
            }
            for e in events
        ],
    }


def grant_support_access(
    database: Session, organization: Organization, actor: User, hours: int, reason: str
) -> dict[str, Any]:
    if hours < 1 or hours > SUPPORT_MAX_HOURS:
        raise OwnerActionInvalid(f"Support access lasts 1 to {SUPPORT_MAX_HOURS} hours", status_code=422)
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise OwnerActionInvalid("Give a reason for support access", status_code=422)
    now = _now()
    # Only one open grant at a time: a new grant replaces the old one.
    for grant in database.scalars(
        select(SupportAccessGrant).where(
            SupportAccessGrant.organization_id == organization.id,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        )
    ).all():
        grant.revoked_at = now
        grant.revoked_by_user_id = actor.id
    grant = SupportAccessGrant(
        organization_id=organization.id,
        granted_by_user_id=actor.id,
        reason=clean_reason[:300],
        created_at=now,
        expires_at=now + timedelta(hours=hours),
    )
    database.add(grant)
    database.flush()
    _audit(
        database, organization.id, actor, "SUPPORT_ACCESS_GRANTED", "SUPPORT_ACCESS_GRANT", grant.id,
        {"hours": hours},
    )
    database.commit()
    return _grant_view(grant, now)


def revoke_support_access(
    database: Session, organization: Organization, actor: User, grant_id: int
) -> dict[str, Any]:
    grant = database.get(SupportAccessGrant, grant_id)
    if grant is None or grant.organization_id != organization.id:
        raise OwnerTargetNotFound
    now = _now()
    if grant.revoked_at is None:
        grant.revoked_at = now
        grant.revoked_by_user_id = actor.id
        _audit(database, organization.id, actor, "SUPPORT_ACCESS_REVOKED", "SUPPORT_ACCESS_GRANT", grant.id)
        database.commit()
    return _grant_view(grant, now)


def record_support_event(
    database: Session, grant: SupportAccessGrant, hq_user: User, method: str, path: str, status_code: int
) -> None:
    database.add(
        SupportAccessEvent(
            grant_id=grant.id,
            organization_id=grant.organization_id,
            hq_user_id=hq_user.id,
            method=method[:10],
            path=path[:300],
            status_code=status_code,
        )
    )
    database.commit()


__all__ = [
    "ADMIN_ROLES",
    "OwnerActionInvalid",
    "OwnerTargetNotFound",
]
