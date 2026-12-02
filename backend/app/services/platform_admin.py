from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings as app_settings
from app.db.enums import ADMIN_ROLES, InvitationStatus, MembershipRole, MembershipStatus, OrganizationType
from app.db.models import (
    AuditLog,
    Organization,
    OrganizationExperienceConfig,
    OrganizationInvitation,
    OrganizationMembership,
    PlatformAuditLog,
    PlatformSetting,
    SupportAccessGrant,
    User,
)
from app.db.models.experience import DashboardLayout
from app.services.organizations import active_manager_count

logger = logging.getLogger("harbour.platform_admin")


class AdminNotFound(Exception):
    pass


class AdminConflict(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AdminInvalid(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# Only settings with real enforcement are listed here.
SETTING_DEFINITIONS: dict[str, dict[str, Any]] = {
    "registration_enabled": {
        "default": True,
        "label": "Public registration",
        "description": (
            "When off, POST /api/v1/auth/register is rejected. Invitation "
            "acceptance and existing accounts are unaffected."
        ),
        "scope": "platform-wide",
    },
    "conversations_enabled": {
        "default": True,
        "label": "Conversations",
        "description": (
            "When off, starting conversations and sending messages is rejected "
            "in every organization. Existing history stays readable. This never "
            "grants access; membership and role checks still apply."
        ),
        "scope": "platform-wide",
    },
}


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ audit
def record_audit(
    database: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: int | str,
    summary: str,
    *,
    outcome: str = "SUCCESS",
    organization_id: int | None = None,
    user_id: int | None = None,
    details: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> PlatformAuditLog | AuditLog:
    # v2 privacy wall: actions taken by a workspace's own people are recorded
    # in that workspace's audit log, never in the HQ log (which HQ can read).
    if actor is not None and not actor.is_platform_admin and organization_id is not None:
        tenant_entry = AuditLog(
            organization_id=organization_id,
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details={**(details or {}), "summary": summary[:300], "outcome": outcome},
        )
        database.add(tenant_entry)
        return tenant_entry
    entry = PlatformAuditLog(
        actor_user_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        target_organization_id=organization_id,
        target_user_id=user_id,
        outcome=outcome,
        summary=summary[:500],
        details=details,
        request_id=request_id,
    )
    database.add(entry)
    return entry


def record_failure(
    database: Session,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: int | str,
    reason: str,
    *,
    organization_id: int | None = None,
    user_id: int | None = None,
) -> None:
    database.rollback()
    record_audit(
        database,
        actor,
        action,
        entity_type,
        entity_id,
        f"Rejected: {reason}",
        outcome="FAILURE",
        organization_id=organization_id,
        user_id=user_id,
    )
    database.commit()


def audit_item(entry: PlatformAuditLog) -> dict[str, Any]:
    actor = entry.actor
    return {
        "id": entry.id,
        "created_at": entry.created_at,
        "actor_user_id": entry.actor_user_id,
        "actor_name": actor.full_name if actor else None,
        "actor_email": actor.email if actor else None,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "target_organization_id": entry.target_organization_id,
        "target_user_id": entry.target_user_id,
        "outcome": entry.outcome,
        "summary": entry.summary,
        "details": entry.details,
    }


def search_audit(
    database: Session,
    *,
    query: str | None,
    actor_user_id: int | None,
    action: str | None,
    organization_id: int | None,
    user_id: int | None,
    outcome: str | None,
    start: datetime | None,
    end: datetime | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    conditions = []
    if actor_user_id is not None:
        conditions.append(PlatformAuditLog.actor_user_id == actor_user_id)
    if action:
        conditions.append(PlatformAuditLog.action == action)
    if organization_id is not None:
        conditions.append(PlatformAuditLog.target_organization_id == organization_id)
    if user_id is not None:
        conditions.append(PlatformAuditLog.target_user_id == user_id)
    if outcome:
        conditions.append(PlatformAuditLog.outcome == outcome)
    if start is not None:
        conditions.append(PlatformAuditLog.created_at >= start)
    if end is not None:
        conditions.append(PlatformAuditLog.created_at <= end)
    if query:
        like = f"%{_escape(query)}%"
        conditions.append(
            or_(
                PlatformAuditLog.summary.ilike(like, escape="\\"),
                PlatformAuditLog.action.ilike(like, escape="\\"),
                PlatformAuditLog.entity_id.ilike(like, escape="\\"),
            )
        )
    total = int(
        database.scalar(select(func.count(PlatformAuditLog.id)).where(*conditions)) or 0
    )
    rows = database.scalars(
        select(PlatformAuditLog)
        .options(selectinload(PlatformAuditLog.actor))
        .where(*conditions)
        .order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "items": [audit_item(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --------------------------------------------------------------- settings
def get_settings(database: Session) -> list[dict[str, Any]]:
    stored = {row.key: row for row in database.scalars(select(PlatformSetting)).all()}
    result = []
    for key, definition in SETTING_DEFINITIONS.items():
        row = stored.get(key)
        result.append(
            {
                "key": key,
                "label": definition["label"],
                "description": definition["description"],
                "scope": definition["scope"],
                "value": row.value if row is not None else definition["default"],
                "is_default": row is None,
                "updated_at": row.updated_at if row is not None else None,
                "updated_by_user_id": row.updated_by_user_id if row is not None else None,
            }
        )
    return result


def setting_value(database: Session, key: str) -> Any:
    row = database.get(PlatformSetting, key)
    return row.value if row is not None else SETTING_DEFINITIONS[key]["default"]


def update_settings(
    database: Session, actor: User, changes: dict[str, Any]
) -> list[dict[str, Any]]:
    if not changes:
        raise AdminInvalid("No settings were provided")
    for key, value in changes.items():
        if key not in SETTING_DEFINITIONS:
            raise AdminInvalid(f"Unknown setting: {key}")
        if not isinstance(value, bool):
            raise AdminInvalid(f"Setting {key} must be true or false")
    for key, value in changes.items():
        previous = setting_value(database, key)
        row = database.get(PlatformSetting, key)
        if row is None:
            database.add(PlatformSetting(key=key, value=value, updated_by_user_id=actor.id))
        else:
            row.value = value
            row.updated_by_user_id = actor.id
        record_audit(
            database,
            actor,
            "PLATFORM_SETTING_CHANGED",
            "PLATFORM_SETTING",
            key,
            f"Setting {key} changed from {previous} to {value}",
            details={"from": previous, "to": value},
        )
    database.commit()
    return get_settings(database)


# ------------------------------------------------------------------ stats
def _count(database: Session, statement) -> int:
    return int(database.scalar(statement) or 0)


def dashboard_stats(database: Session) -> dict[str, Any]:
    now = _now()
    org_total = _count(database, select(func.count(Organization.id)))
    org_active = _count(
        database, select(func.count(Organization.id)).where(Organization.is_active.is_(True))
    )
    user_total = _count(database, select(func.count(User.id)))
    user_active = _count(
        database, select(func.count(User.id)).where(User.is_active.is_(True))
    )
    memberships = {
        role.value: _count(
            database,
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.role == role,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            ),
        )
        for role in MembershipRole
    }
    pending = _count(
        database,
        select(func.count(OrganizationInvitation.id)).where(
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > now,
        ),
    )
    recent_orgs = database.scalars(
        select(Organization).order_by(Organization.created_at.desc(), Organization.id.desc()).limit(5)
    ).all()
    recent_activity = database.scalars(
        select(PlatformAuditLog)
        .options(selectinload(PlatformAuditLog.actor))
        .order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .limit(8)
    ).all()
    expired_invitations = _count(
        database,
        select(func.count(OrganizationInvitation.id)).where(
            or_(
                OrganizationInvitation.status == InvitationStatus.EXPIRED,
                (OrganizationInvitation.status == InvitationStatus.PENDING) & (OrganizationInvitation.expires_at <= now),
            )
        ),
    )
    active_org_ids = database.scalars(
        select(Organization.id).where(Organization.is_active.is_(True))
    ).all()
    orgs_with_admin = set(
        database.scalars(
            select(OrganizationMembership.organization_id).where(
                OrganizationMembership.role.in_(ADMIN_ROLES),
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            ).distinct()
        ).all()
    )
    orgs_without_admin = sum(1 for oid in active_org_ids if oid not in orgs_with_admin)

    # v2 privacy wall: HQ sees counts, never the people inside a workspace.
    active_support_grants = _count(
        database,
        select(func.count(SupportAccessGrant.id)).where(
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        ),
    )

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
        "memberships": {"active_by_role": memberships, "active_total": sum(memberships.values())},
        "pending_invitations": pending,
        "expired_invitations": expired_invitations,
        "orgs_without_admin": orgs_without_admin,
        "active_support_grants": active_support_grants,
        "recent_organizations": [
            {
                "id": org.id,
                "name": org.name,
                "organization_type": org.organization_type.value,
                "is_active": org.is_active,
                "created_at": org.created_at,
            }
            for org in recent_orgs
        ],
        "recent_activity": [audit_item(entry) for entry in recent_activity],
        "warnings": operational_warnings(database),
    }


# ------------------------------------------------------------ operations
def operational_warnings(database: Session) -> list[dict[str, Any]]:
    now = _now()
    warnings: list[dict[str, Any]] = []
    no_manager = database.execute(
        select(Organization.id, Organization.name).where(
            Organization.is_active.is_(True),
            ~select(OrganizationMembership.id)
            .where(
                OrganizationMembership.organization_id == Organization.id,
                OrganizationMembership.role == MembershipRole.MANAGER,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
            .exists(),
        )
    ).all()
    for org_id, name in no_manager[:20]:
        warnings.append(
            {
                "code": "ORG_WITHOUT_MANAGER",
                "severity": "high",
                "message": f"{name} has no active manager",
                "organization_id": org_id,
            }
        )
    expired = _count(
        database,
        select(func.count(OrganizationInvitation.id)).where(
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at <= now,
        ),
    )
    if expired:
        warnings.append(
            {
                "code": "EXPIRED_PENDING_INVITATIONS",
                "severity": "low",
                "message": f"{expired} pending invitation(s) have passed their expiry date",
                "organization_id": None,
            }
        )
    day_ago = now - timedelta(days=1)
    failures = _count(
        database,
        select(func.count(PlatformAuditLog.id)).where(
            PlatformAuditLog.outcome == "FAILURE",
            PlatformAuditLog.created_at >= day_ago,
        ),
    )
    if failures:
        warnings.append(
            {
                "code": "RECENT_ADMIN_FAILURES",
                "severity": "medium",
                "message": f"{failures} rejected admin action(s) in the last 24 hours",
                "organization_id": None,
            }
        )
    suspended_orgs = _count(
        database, select(func.count(Organization.id)).where(Organization.is_active.is_(False))
    )
    if suspended_orgs:
        warnings.append(
            {
                "code": "SUSPENDED_ORGANIZATIONS",
                "severity": "info",
                "message": f"{suspended_orgs} organization(s) are suspended",
                "organization_id": None,
            }
        )
    return warnings


def operations_report(database: Session) -> dict[str, Any]:
    try:
        database.execute(text("SELECT 1"))
        database_status = {"status": "ok", "detail": "Query succeeded"}
    except Exception:
        database_status = {"status": "error", "detail": "Database query failed"}
    configuration = [
        {
            "name": "JWT secret",
            "status": "ok" if app_settings.jwt_secret_key else "problem",
            "detail": "Configured" if app_settings.jwt_secret_key else "JWT_SECRET_KEY is not set",
        },
        {
            "name": "Public app URL",
            "status": "ok",
            "detail": app_settings.public_app_base_url,
        },
        {
            "name": "Allowed frontend origins",
            "status": "ok" if app_settings.cors_origins else "problem",
            "detail": ", ".join(app_settings.cors_origins) or "None configured",
        },
    ]
    return {
        "checked_at": _now(),
        "database": database_status,
        "configuration": configuration,
        "warnings": operational_warnings(database),
        "application_errors": {
            "captured": False,
            "detail": (
                "Harbour does not persist application error logs, so recent "
                "server errors cannot be shown here. Rejected admin actions "
                "are available in the audit log."
            ),
        },
        "email_delivery": {
            "captured": False,
            "detail": _email_status_text(),
        },
    }


def _email_status_text() -> str:
    from app.services.email import email_provider

    provider = email_provider()
    if provider is None:
        return "No email service is set up (BREVO_API_KEY, RESEND_API_KEY or SMTP_HOST), so invitation and password emails are not sent."
    label = {"resend": "Resend", "brevo": "Brevo"}.get(provider) or f"SMTP ({app_settings.smtp_host})"
    return f"Emails are sent through {label}. Failures are written to the backend log."


# ---------------------------------------------------------- organizations
ORG_SORTS = {
    "name": Organization.name,
    "created_at": Organization.created_at,
    "type": Organization.organization_type,
}


def _member_counts(database: Session, org_ids: list[int]) -> dict[int, int]:
    if not org_ids:
        return {}
    rows = database.execute(
        select(OrganizationMembership.organization_id, func.count(OrganizationMembership.id))
        .where(OrganizationMembership.organization_id.in_(org_ids))
        .group_by(OrganizationMembership.organization_id)
    ).all()
    return {org_id: count for org_id, count in rows}


def _role_counts(database: Session, org_ids: list[int]) -> dict[int, dict[str, int]]:
    """Active members per role per organization (numbers only, no identities)."""
    if not org_ids:
        return {}
    rows = database.execute(
        select(
            OrganizationMembership.organization_id,
            OrganizationMembership.role,
            func.count(OrganizationMembership.id),
        )
        .where(
            OrganizationMembership.organization_id.in_(org_ids),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
        .group_by(OrganizationMembership.organization_id, OrganizationMembership.role)
    ).all()
    result: dict[int, dict[str, int]] = {}
    for org_id, role, count in rows:
        result.setdefault(org_id, {})[MembershipRole(role).value] = int(count)
    return result


def _disabled_features(database: Session, org_ids: list[int]) -> dict[int, list[str]]:
    if not org_ids:
        return {}
    rows = database.execute(
        select(
            OrganizationExperienceConfig.organization_id,
            OrganizationExperienceConfig.disabled_features,
        ).where(OrganizationExperienceConfig.organization_id.in_(org_ids))
    ).all()
    return {org_id: list(disabled or []) for org_id, disabled in rows}


def plan_label(plan: str | None) -> str:
    from app.core.plans import label

    return label(plan)


def _org_summary(
    org: Organization,
    counts: dict[int, int],
    roles: dict[int, dict[str, int]],
    disabled: dict[int, list[str]],
) -> dict[str, Any]:
    by_role = roles.get(org.id, {})
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "organization_type": org.organization_type.value,
        "is_active": org.is_active,
        "created_at": org.created_at,
        "member_count": counts.get(org.id, 0),
        "members_by_role": by_role,
        "has_owner": by_role.get(MembershipRole.OWNER.value, 0) > 0,
        "admin_count": sum(by_role.get(role.value, 0) for role in ADMIN_ROLES),
        "plan": org.plan,
        "plan_label": plan_label(org.plan),
        "subscription_status": org.subscription_status.value if org.subscription_status else None,
        "trial_ends_at": org.trial_ends_at,
        "deletion_requested_at": org.deletion_requested_at,
        "disabled_features": disabled.get(org.id, []),
    }


def set_subscription(
    database: Session,
    actor: User,
    organization_id: int,
    *,
    plan: str | None,
    subscription_status: str | None,
    extend_trial_days: int | None,
) -> dict[str, Any]:
    """HQ sets a workspace's plan and billing status by hand (no payments yet)."""
    from datetime import timedelta

    from app.core.plans import PLANS
    from app.db.enums import SubscriptionStatus

    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound
    before = {
        "plan": org.plan,
        "subscription_status": org.subscription_status.value,
        "trial_ends_at": org.trial_ends_at.isoformat() if org.trial_ends_at else None,
    }
    if plan is not None:
        if plan not in PLANS:
            raise AdminInvalid("Choose a plan from the list")
        org.plan = plan
    if subscription_status is not None:
        try:
            status_value = SubscriptionStatus(subscription_status)
        except ValueError:
            raise AdminInvalid("Choose a status from the list") from None
        if status_value == SubscriptionStatus.SUSPENDED:
            raise AdminInvalid("Use Suspend on the workspace page to suspend a workspace")
        org.subscription_status = status_value
    if extend_trial_days:
        start = org.trial_ends_at
        if start is not None and start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        base = start if start is not None and start > _now() else _now()
        org.trial_ends_at = base + timedelta(days=extend_trial_days)
        if org.subscription_status != SubscriptionStatus.ACTIVE:
            org.subscription_status = SubscriptionStatus.TRIAL
    after = {
        "plan": org.plan,
        "subscription_status": org.subscription_status.value,
        "trial_ends_at": org.trial_ends_at.isoformat() if org.trial_ends_at else None,
    }
    record_audit(
        database, actor, "ORGANIZATION_PLAN_CHANGED", "ORGANIZATION", org.id,
        f"Plan for {org.name}: {after['plan']} · {after['subscription_status']}",
        organization_id=org.id, details={"from": before, "to": after},
    )
    database.commit()
    return _org_summary(org, _member_counts(database, [org.id]), _role_counts(database, [org.id]), _disabled_features(database, [org.id]))


def list_organizations(
    database: Session,
    *,
    query: str | None,
    organization_type: str | None,
    is_active: bool | None,
    sort: str,
    direction: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    conditions = []
    if query:
        like = f"%{_escape(query)}%"
        conditions.append(
            or_(
                Organization.name.ilike(like, escape="\\"),
                Organization.slug.ilike(like, escape="\\"),
            )
        )
    if organization_type:
        conditions.append(Organization.organization_type == organization_type)
    if is_active is not None:
        conditions.append(Organization.is_active.is_(is_active))
    column = ORG_SORTS.get(sort, Organization.name)
    ordering = column.desc() if direction == "desc" else column.asc()
    total = _count(database, select(func.count(Organization.id)).where(*conditions))
    orgs = database.scalars(
        select(Organization)
        .where(*conditions)
        .order_by(ordering, Organization.id)
        .offset(offset)
        .limit(limit)
    ).all()
    ids = [org.id for org in orgs]
    counts = _member_counts(database, ids)
    roles = _role_counts(database, ids)
    disabled = _disabled_features(database, ids)
    return {
        "items": [_org_summary(org, counts, roles, disabled) for org in orgs],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def _membership_row(membership: OrganizationMembership) -> dict[str, Any]:
    return {
        "membership_id": membership.id,
        "user_id": membership.user_id,
        "full_name": membership.user.full_name,
        "email": membership.user.email,
        "user_is_active": membership.user.is_active,
        "role": membership.role.value,
        "status": membership.status.value,
        "created_at": membership.created_at,
    }


def organization_detail(database: Session, organization_id: int) -> dict[str, Any]:
    """HQ view of one workspace: metadata and counts only (v2 privacy wall).

    Names, emails, membership rows and invitation addresses are never part of
    this payload; HQ can only see those through an owner-approved support
    session (see :mod:`app.services.support_access`).
    """
    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound
    ids = [org.id]
    summary = _org_summary(
        org,
        _member_counts(database, ids),
        _role_counts(database, ids),
        _disabled_features(database, ids),
    )
    now = _now()
    pending_invitations = _count(
        database,
        select(func.count(OrganizationInvitation.id)).where(
            OrganizationInvitation.organization_id == org.id,
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > now,
        ),
    )
    grant = database.scalar(
        select(SupportAccessGrant)
        .where(
            SupportAccessGrant.organization_id == org.id,
            SupportAccessGrant.revoked_at.is_(None),
            SupportAccessGrant.expires_at > now,
        )
        .order_by(SupportAccessGrant.expires_at.desc())
        .limit(1)
    )
    experience = database.get(OrganizationExperienceConfig, org.id)
    layouts = database.scalars(
        select(DashboardLayout).where(DashboardLayout.organization_id == org.id)
    ).all()
    settings_view = {
        key: value
        for key, value in (org.settings or {}).items()
        if key in {"timezone", "currency", "language"}
    }
    return {
        **summary,
        "settings": settings_view,
        "pending_invitations": pending_invitations,
        "support_access": {
            "active": grant is not None,
            "expires_at": grant.expires_at if grant else None,
        },
        "experience": {
            "preset": experience.preset if experience else "other",
            "disabled_features": list(experience.disabled_features or []) if experience else [],
        },
        "dashboard_layouts": [
            {
                "role": layout.role,
                "version": layout.version,
                "is_published": layout.published is not None,
                "published_at": layout.published_at,
            }
            for layout in layouts
        ],
    }


def set_organization_active(
    database: Session, actor: User, organization_id: int, is_active: bool, reason: str | None
) -> dict[str, Any]:
    org = database.scalar(
        select(Organization).where(Organization.id == organization_id).with_for_update()
    )
    if org is None:
        raise AdminNotFound
    if org.is_active == is_active:
        raise AdminConflict(
            "Organization is already active" if is_active else "Organization is already suspended"
        )
    org.is_active = is_active
    verb = "reactivated" if is_active else "suspended"
    record_audit(
        database,
        actor,
        "ORGANIZATION_REACTIVATED" if is_active else "ORGANIZATION_SUSPENDED",
        "ORGANIZATION",
        org.id,
        f"Organization {org.name} {verb}" + (f": {reason}" if reason else ""),
        organization_id=org.id,
    )
    database.commit()
    return organization_detail(database, organization_id)


# ------------------------------------------------------------------ users
USER_SORTS = {
    "name": User.full_name,
    "email": User.email,
    "created_at": User.created_at,
}


def _user_summary(user: User, memberships: list[OrganizationMembership]) -> dict[str, Any]:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "is_active": user.is_active,
        "is_platform_admin": user.is_platform_admin,
        "created_at": user.created_at,
        "membership_count": len(memberships),
        "roles": sorted({m.role.value for m in memberships if m.status == MembershipStatus.ACTIVE}),
    }


def list_users(
    database: Session,
    *,
    query: str | None,
    is_active: bool | None,
    role: str | None,
    platform_admin: bool | None,
    sort: str,
    direction: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    conditions = []
    if query:
        like = f"%{_escape(query)}%"
        conditions.append(
            or_(
                User.full_name.ilike(like, escape="\\"),
                User.email.ilike(like, escape="\\"),
            )
        )
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))
    if platform_admin is not None:
        conditions.append(User.is_platform_admin.is_(platform_admin))
    if role:
        conditions.append(
            select(OrganizationMembership.id)
            .where(
                OrganizationMembership.user_id == User.id,
                OrganizationMembership.role == role,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
            .exists()
        )
    column = USER_SORTS.get(sort, User.full_name)
    ordering = column.desc() if direction == "desc" else column.asc()
    total = _count(database, select(func.count(User.id)).where(*conditions))
    users = database.scalars(
        select(User)
        .options(selectinload(User.memberships))
        .where(*conditions)
        .order_by(ordering, User.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "items": [_user_summary(user, list(user.memberships)) for user in users],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def user_detail(database: Session, user_id: int) -> dict[str, Any]:
    user = database.scalar(
        select(User)
        .options(
            selectinload(User.memberships).selectinload(OrganizationMembership.organization)
        )
        .where(User.id == user_id)
    )
    if user is None:
        raise AdminNotFound
    invitations = database.scalars(
        select(OrganizationInvitation)
        .options(selectinload(OrganizationInvitation.organization))
        .where(func.lower(OrganizationInvitation.email) == user.email.lower())
        .order_by(OrganizationInvitation.created_at.desc())
        .limit(50)
    ).all()
    memberships = list(user.memberships)
    return {
        **_user_summary(user, memberships),
        "memberships": [
            {
                "membership_id": m.id,
                "organization_id": m.organization_id,
                "organization_name": m.organization.name,
                "organization_is_active": m.organization.is_active,
                "role": m.role.value,
                "status": m.status.value,
            }
            for m in memberships
        ],
        "invitations": [
            {
                "id": invitation.id,
                "organization_id": invitation.organization_id,
                "organization_name": invitation.organization.name,
                "role": invitation.role.value,
                "status": invitation.status.value,
                "expires_at": invitation.expires_at,
            }
            for invitation in invitations
        ],
        "onboarding_incomplete": not memberships,
        "last_login_captured": False,
    }


def set_user_active(
    database: Session, actor: User, user_id: int, is_active: bool, reason: str | None
) -> dict[str, Any]:
    user = database.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise AdminNotFound
    if not is_active:
        if user.id == actor.id:
            raise AdminConflict("You cannot suspend your own account")
        if user.is_platform_admin:
            raise AdminConflict("Platform administrators cannot be suspended here")
    if user.is_active == is_active:
        raise AdminConflict(
            "User is already active" if is_active else "User is already suspended"
        )
    user.is_active = is_active
    record_audit(
        database,
        actor,
        "USER_REACTIVATED" if is_active else "USER_SUSPENDED",
        "USER",
        user.id,
        f"User {user.email} {'reactivated' if is_active else 'suspended'}"
        + (f": {reason}" if reason else ""),
        user_id=user.id,
    )
    database.commit()
    return user_detail(database, user_id)


# ------------------------------------------------------------ memberships
def update_membership(
    database: Session,
    actor: User,
    membership_id: int,
    role: MembershipRole | None,
    member_status: MembershipStatus | None,
) -> dict[str, Any]:
    if role is None and member_status is None:
        raise AdminInvalid("Provide a role or a status")
    membership = database.scalar(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(OrganizationMembership.id == membership_id)
    )
    if membership is None:
        raise AdminNotFound
    org_id = membership.organization_id
    database.scalar(select(Organization.id).where(Organization.id == org_id).with_for_update())
    new_role = role or membership.role
    new_status = member_status or membership.status
    if new_role == membership.role and new_status == membership.status:
        raise AdminConflict("Membership already has those values")
    from app.services.organizations import active_admin_count
    was_manager = (
        membership.role == MembershipRole.MANAGER
        and membership.status == MembershipStatus.ACTIVE
    )
    stays_manager = new_role == MembershipRole.MANAGER and new_status == MembershipStatus.ACTIVE
    if was_manager and not stays_manager and active_manager_count(database, org_id) <= 1:
        raise AdminConflict("An organization must keep at least one active manager")

    was_admin = (
        membership.role == MembershipRole.ORGANIZATION_ADMIN
        and membership.status == MembershipStatus.ACTIVE
    )
    stays_admin = new_role == MembershipRole.ORGANIZATION_ADMIN and new_status == MembershipStatus.ACTIVE
    if was_admin and not stays_admin and active_admin_count(database, org_id) <= 1:
        raise AdminConflict("Cannot remove the only active Organization Admin without assigning a replacement first.")
    previous = {"role": membership.role.value, "status": membership.status.value}
    membership.role = new_role
    membership.status = new_status
    record_audit(
        database,
        actor,
        "MEMBERSHIP_UPDATED",
        "ORGANIZATION_MEMBERSHIP",
        membership.id,
        f"Membership of {membership.user.email} changed from "
        f"{previous['role']}/{previous['status']} to {new_role.value}/{new_status.value}",
        organization_id=org_id,
        user_id=membership.user_id,
        details={"from": previous, "to": {"role": new_role.value, "status": new_status.value}},
    )
    database.commit()
    return organization_detail(database, org_id)



# -------------------------------------------------- organization admins & lifecycle
def create_organization(
    database: Session,
    actor: User,
    *,
    name: str,
    organization_type: str,
    slug: str | None = None,
    description: str | None = None,
    address: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    timezone: str | None = None,
    preset: str | None = None,
    is_active: bool = True,
    admin_user_id: int | None = None,
    admin_invite_email: str | None = None,
    admin_invite_name: str | None = None,
) -> dict[str, Any]:
    from app.services.organizations import organization_slug
    from app.services.experience import TYPE_PRESET, default_layout

    if not name or not name.strip():
        raise AdminInvalid("Organization name must not be blank")
    clean_name = name.strip()
    clean_slug = slug.strip().lower() if slug else organization_slug(clean_name)
    if not clean_slug:
        clean_slug = organization_slug(clean_name)

    existing = database.scalar(select(Organization.id).where(Organization.slug == clean_slug))
    if existing is not None:
        raise AdminConflict(f"An organization with slug '{clean_slug}' already exists")

    settings = {
        "description": description.strip() if description else None,
        "address": address.strip() if address else None,
        "contact_email": contact_email.strip().lower() if contact_email else None,
        "contact_phone": contact_phone.strip() if contact_phone else None,
        "timezone": timezone.strip() if timezone else "UTC",
    }
    org = Organization(
        name=clean_name,
        slug=clean_slug,
        organization_type=OrganizationType(organization_type),
        is_active=is_active,
        settings=settings,
    )
    database.add(org)
    database.flush()

    chosen_preset = preset if preset in ("hostel", "residential", "commercial", "other") else TYPE_PRESET.get(org.organization_type, "other")
    config = OrganizationExperienceConfig(
        organization_id=org.id,
        preset=chosen_preset,
        labels={},
        disabled_features=[],
    )
    database.add(config)
    for role in ("RESIDENT", "STAFF", "MANAGER"):
        database.add(
            DashboardLayout(
                organization_id=org.id,
                role=role,
                version=1,
                draft=default_layout(chosen_preset, role),
                published=default_layout(chosen_preset, role),
                published_at=_now(),
            )
        )

    record_audit(
        database,
        actor,
        "ORGANIZATION_CREATED",
        "ORGANIZATION",
        org.id,
        f"Organization {clean_name} was created by Platform Admin",
        organization_id=org.id,
        details={"name": clean_name, "slug": clean_slug, "type": org.organization_type.value},
    )
    database.flush()

    invitation_info = None
    assigned_admin_info = None
    if admin_user_id is not None:
        # v2: HQ cannot browse or pick people; it invites the owner by email.
        raise AdminInvalid("Invite the workspace owner by email instead of picking a user")
    if admin_invite_email and admin_invite_email.strip():
        invitation_info = invite_organization_admin(
            database,
            actor,
            org.id,
            admin_invite_email.strip(),
            admin_invite_name,
            role=MembershipRole.OWNER,
            commit=False,
        )

    database.commit()
    detail = organization_detail(database, org.id)
    if invitation_info:
        detail["invitation"] = invitation_info
    if assigned_admin_info:
        detail["assigned_admin"] = assigned_admin_info
    return detail


def update_organization(
    database: Session,
    actor: User,
    organization_id: int,
    *,
    name: str | None = None,
    organization_type: str | None = None,
    description: str | None = None,
    address: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    timezone: str | None = None,
) -> dict[str, Any]:
    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound
    changes = {}
    if name is not None and name.strip() and name.strip() != org.name:
        changes["name"] = {"from": org.name, "to": name.strip()}
        org.name = name.strip()
    if organization_type is not None:
        new_type = OrganizationType(organization_type)
        if new_type != org.organization_type:
            changes["organization_type"] = {"from": org.organization_type.value, "to": new_type.value}
            org.organization_type = new_type
    settings = dict(org.settings or {})
    if description is not None:
        settings["description"] = description.strip() if description else None
    if address is not None:
        settings["address"] = address.strip() if address else None
    if contact_email is not None:
        settings["contact_email"] = contact_email.strip().lower() if contact_email else None
    if contact_phone is not None:
        settings["contact_phone"] = contact_phone.strip() if contact_phone else None
    if timezone is not None:
        settings["timezone"] = timezone.strip() if timezone else "UTC"
    org.settings = settings
    record_audit(
        database,
        actor,
        "ORGANIZATION_UPDATED",
        "ORGANIZATION",
        org.id,
        f"Organization {org.name} details were updated",
        organization_id=org.id,
        details=changes,
    )
    database.commit()
    return organization_detail(database, org.id)


def list_organization_admins(database: Session, organization_id: int) -> dict[str, Any]:
    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound

    memberships = database.scalars(
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.user))
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role.in_(ADMIN_ROLES),
        )
        .order_by(OrganizationMembership.status, OrganizationMembership.created_at.desc())
    ).all()

    invitations = database.scalars(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == organization_id,
            OrganizationInvitation.role.in_(ADMIN_ROLES),
            OrganizationInvitation.status == InvitationStatus.PENDING,
            OrganizationInvitation.expires_at > _now(),
        )
        .order_by(OrganizationInvitation.created_at.desc())
    ).all()

    admins_list = []
    from app.services.invitations import invite_url
    for m in memberships:
        last_log = database.scalar(
            select(PlatformAuditLog.created_at)
            .where(
                PlatformAuditLog.target_organization_id == organization_id,
                PlatformAuditLog.actor_user_id == m.user_id,
            )
            .order_by(PlatformAuditLog.created_at.desc())
            .limit(1)
        )
        admins_list.append({
            "membership_id": m.id,
            "user_id": m.user_id,
            "full_name": m.user.full_name,
            "email": m.user.email,
            "role": m.role.value,
            "is_owner": m.role == MembershipRole.OWNER,
            "is_backup_owner": bool(m.is_backup_owner),
            "status": m.status.value,
            "assigned_at": m.created_at,
            "last_activity": last_log or m.updated_at,
        })

    invitations_list = [
        {
            "id": inv.id,
            "email": inv.email,
            "status": inv.status.value,
            "created_at": inv.created_at,
            "expires_at": inv.expires_at,
            "invite_url": invite_url(inv.token_hash),
        }
        for inv in invitations
    ]

    active_count = sum(1 for a in admins_list if a["status"] == "ACTIVE")
    return {
        "organization_id": org.id,
        "organization_name": org.name,
        "total_admins": len(admins_list),
        "active_admins": active_count,
        "pending_invitations": invitations_list,
        "administrators": admins_list,
        "admins": admins_list,
        "invitations": invitations_list,
    }


def list_eligible_admin_users(database: Session, organization_id: int, query: str | None = None) -> list[dict[str, Any]]:
    """Members of *this* workspace who could be promoted to co-admin.

    v2: the search never leaves the organization, so admins cannot discover
    people from other workspaces.
    """
    conditions = [
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.status == MembershipStatus.ACTIVE,
        OrganizationMembership.role.not_in(ADMIN_ROLES),
    ]
    if query and query.strip():
        like = f"%{_escape(query.strip())}%"
        conditions.append(
            or_(
                User.full_name.ilike(like, escape="\\"),
                User.email.ilike(like, escape="\\"),
            )
        )
    rows = database.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(*conditions)
        .order_by(User.full_name)
        .limit(30)
    ).all()
    return [
        {
            "user_id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "is_active": user.is_active,
            "current_role_in_org": membership.role.value,
            "current_org_role": membership.role.value,
            "is_already_admin": False,
        }
        for membership, user in rows
    ]


def assign_organization_admin(
    database: Session, actor: User, organization_id: int, user_id: int
) -> dict[str, Any]:
    """Promote an existing active member of this workspace to co-admin."""
    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
    )
    if membership is None or membership.status != MembershipStatus.ACTIVE:
        raise AdminNotFound
    if membership.role == MembershipRole.OWNER:
        raise AdminConflict("The owner already has every permission")
    if membership.role == MembershipRole.MANAGER and active_manager_count(database, organization_id) <= 1:
        raise AdminConflict("Promote another manager first; the workspace needs at least one manager")
    prev_role = membership.role.value
    membership.role = MembershipRole.ORGANIZATION_ADMIN
    record_audit(
        database,
        actor,
        "ORGANIZATION_ADMIN_ASSIGNED",
        "ORGANIZATION_MEMBERSHIP",
        membership.id,
        f"Promoted member from {prev_role} to co-admin",
        organization_id=organization_id,
        user_id=user_id,
        details={"from": prev_role},
    )
    database.commit()
    return list_organization_admins(database, organization_id)


def remove_organization_admin(
    database: Session, actor: User, organization_id: int, membership_id: int, force: bool = False
) -> dict[str, Any]:
    membership = database.get(OrganizationMembership, membership_id)
    if membership is None or membership.organization_id != organization_id:
        raise AdminNotFound
    if membership.role == MembershipRole.OWNER:
        raise AdminConflict("The owner cannot be removed. Transfer ownership first.")
    if membership.role != MembershipRole.ORGANIZATION_ADMIN:
        raise AdminConflict("Membership is not a co-admin")

    active_count = database.scalar(
        select(func.count(OrganizationMembership.id)).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role.in_(ADMIN_ROLES),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    ) or 0

    if active_count <= 1 and not force and membership.status == MembershipStatus.ACTIVE:
        raise AdminConflict(
            "Cannot remove the only active Organization Admin without assigning a replacement first. Use replacement or emergency recovery procedure."
        )

    user = database.get(User, membership.user_id)
    user_name = user.full_name if user else f"User #{membership.user_id}"
    user_email = user.email if user else ""

    membership.status = MembershipStatus.INACTIVE
    membership.is_backup_owner = False
    record_audit(
        database,
        actor,
        "ORGANIZATION_ADMIN_REMOVED",
        "ORGANIZATION_MEMBERSHIP",
        membership.id,
        "Removed a co-admin",
        organization_id=organization_id,
        user_id=membership.user_id,
        details={"force": force},
    )
    database.commit()
    return list_organization_admins(database, organization_id)


def invite_organization_admin(
    database: Session,
    actor: User,
    organization_id: int,
    email: str,
    full_name: str | None = None,
    *,
    role: MembershipRole = MembershipRole.ORGANIZATION_ADMIN,
    commit: bool = True,
) -> dict[str, Any]:
    from app.services.invitations import _new_invitation, _clear_stale_pending, invite_url

    org = database.get(Organization, organization_id)
    if org is None:
        raise AdminNotFound
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise AdminInvalid("Enter a valid email address")

    existing = database.scalar(
        select(OrganizationMembership.id)
        .join(User)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.role.in_(ADMIN_ROLES),
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            func.lower(User.email) == clean_email,
        )
    )
    if existing is not None:
        raise AdminConflict(f"A user with email {clean_email} is already an active administrator.")
    if role == MembershipRole.OWNER:
        has_owner = database.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == MembershipRole.OWNER,
            )
        )
        if has_owner is not None:
            raise AdminConflict("This workspace already has an owner.")
    elif role != MembershipRole.ORGANIZATION_ADMIN:
        raise AdminInvalid("Only owner or co-admin invitations are sent from here")

    _clear_stale_pending(database, organization_id, clean_email)
    invitation, token = _new_invitation(
        database, organization_id, actor, clean_email, role
    )
    label = "Owner" if role == MembershipRole.OWNER else "Co-admin"
    record_audit(
        database,
        actor,
        "ORGANIZATION_OWNER_INVITED" if role == MembershipRole.OWNER else "ORGANIZATION_ADMIN_INVITED",
        "ORGANIZATION_INVITATION",
        invitation.id,
        f"Invited {label.lower()} for {org.name}",
        organization_id=organization_id,
        details={"role": role.value},
    )
    if commit:
        database.commit()
    else:
        database.flush()

    inv_url = invite_url(token)
    from app.services.email import deliver_invitation_email

    delivery = deliver_invitation_email(
        recipient_email=clean_email,
        org_name=org.name,
        role=role.value,
        invite_url=inv_url,
        invited_by_name=actor.full_name,
    )

    return {
        "email_delivery": delivery.partition(":")[0],
        "id": invitation.id,
        "email": invitation.email,
        "role": invitation.role.value,
        "status": invitation.status.value,
        "expires_at": invitation.expires_at,
        "created_at": invitation.created_at,
        "token": token,
        "invite_url": inv_url,
        "invite_path": f"/invite/{token}",
    }


def list_platform_invitations(
    database: Session,
    *,
    status: str | None = None,
    role: str | None = None,
    query: str | None = None,
    organization_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    from app.services.invitations import invite_url
    now = _now()
    conditions = []
    if organization_id:
        conditions.append(OrganizationInvitation.organization_id == organization_id)
    if status:
        try:
            enum_status = InvitationStatus(status.upper())
            conditions.append(OrganizationInvitation.status == enum_status)
        except ValueError:
            pass
    if role:
        try:
            enum_role = MembershipRole(role.upper())
            conditions.append(OrganizationInvitation.role == enum_role)
        except ValueError:
            pass
    if query and query.strip():
        like = f"%{_escape(query.strip())}%"
        conditions.append(
            or_(
                OrganizationInvitation.email.ilike(like, escape="\\"),
                Organization.name.ilike(like, escape="\\"),
            )
        )

    base_query = (
        select(OrganizationInvitation)
        .join(Organization, OrganizationInvitation.organization_id == Organization.id)
        .options(
            selectinload(OrganizationInvitation.organization),
            selectinload(OrganizationInvitation.invited_by),
        )
        .where(*conditions)
    )

    total = int(database.scalar(select(func.count()).select_from(base_query.subquery())) or 0)
    invitations = database.scalars(
        base_query.order_by(OrganizationInvitation.created_at.desc()).offset(offset).limit(limit)
    ).all()

    pending_count = int(database.scalar(
        select(func.count(OrganizationInvitation.id)).where(OrganizationInvitation.status == InvitationStatus.PENDING)
    ) or 0)
    accepted_count = int(database.scalar(
        select(func.count(OrganizationInvitation.id)).where(OrganizationInvitation.status == InvitationStatus.ACCEPTED)
    ) or 0)
    expired_count = int(database.scalar(
        select(func.count(OrganizationInvitation.id)).where(OrganizationInvitation.status == InvitationStatus.EXPIRED)
    ) or 0)
    revoked_count = int(database.scalar(
        select(func.count(OrganizationInvitation.id)).where(OrganizationInvitation.status == InvitationStatus.REVOKED)
    ) or 0)

    items = []
    for inv in invitations:
        items.append({
            "id": inv.id,
            "email": inv.email,
            "role": inv.role.value,
            "status": inv.status.value,
            "organization_id": inv.organization_id,
            "organization_name": inv.organization.name if inv.organization else f"Org #{inv.organization_id}",
            "invited_by_user_id": inv.invited_by_user_id,
            "invited_by_name": inv.invited_by.full_name if inv.invited_by else "Platform Admin",
            "created_at": inv.created_at,
            "expires_at": inv.expires_at,
            "accepted_at": inv.accepted_at,
            "is_expired": inv.expires_at < now if inv.expires_at else False,
        })

    return {
        "items": items,
        "total": total,
        "pending_count": pending_count,
        "accepted_count": accepted_count,
        "expired_count": expired_count,
        "revoked_count": revoked_count,
        "limit": limit,
        "offset": offset,
    }


def list_all_platform_admins(
    database: Session,
    *,
    organization_id: int | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    conditions = [OrganizationMembership.role == MembershipRole.ORGANIZATION_ADMIN]
    if organization_id:
        conditions.append(OrganizationMembership.organization_id == organization_id)
    if status:
        try:
            enum_status = MembershipStatus(status.upper())
            conditions.append(OrganizationMembership.status == enum_status)
        except ValueError:
            pass
    if query and query.strip():
        like = f"%{_escape(query.strip())}%"
        conditions.append(
            or_(
                User.full_name.ilike(like, escape="\\"),
                User.email.ilike(like, escape="\\"),
                Organization.name.ilike(like, escape="\\"),
            )
        )

    base_query = (
        select(OrganizationMembership)
        .join(User, OrganizationMembership.user_id == User.id)
        .join(Organization, OrganizationMembership.organization_id == Organization.id)
        .options(
            selectinload(OrganizationMembership.user),
            selectinload(OrganizationMembership.organization),
        )
        .where(*conditions)
    )

    total = int(database.scalar(select(func.count()).select_from(base_query.subquery())) or 0)
    memberships = database.scalars(
        base_query.order_by(OrganizationMembership.created_at.desc()).offset(offset).limit(limit)
    ).all()

    admins_list = []
    for m in memberships:
        last_log = database.scalar(
            select(PlatformAuditLog.created_at)
            .where(
                PlatformAuditLog.target_organization_id == m.organization_id,
                PlatformAuditLog.actor_user_id == m.user_id,
            )
            .order_by(PlatformAuditLog.created_at.desc())
            .limit(1)
        )
        admins_list.append({
            "membership_id": m.id,
            "user_id": m.user_id,
            "full_name": m.user.full_name,
            "email": m.user.email,
            "organization_id": m.organization_id,
            "organization_name": m.organization.name if m.organization else f"Org #{m.organization_id}",
            "organization_is_active": m.organization.is_active if m.organization else False,
            "status": m.status.value,
            "assigned_at": m.created_at,
            "last_activity": last_log or m.updated_at,
        })

    active_count = int(database.scalar(
        select(func.count(OrganizationMembership.id)).where(
            OrganizationMembership.role == MembershipRole.ORGANIZATION_ADMIN,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    ) or 0)

    return {
        "items": admins_list,
        "total": total,
        "active_total": active_count,
        "limit": limit,
        "offset": offset,
    }
