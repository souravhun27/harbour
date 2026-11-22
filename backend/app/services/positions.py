"""Positions and templates (Harbour v2, Stage 2).

Called after the endpoint has passed the central ``authorize()`` check; these
functions enforce the business rules:

* a position must exist in the organization's template and be assignable;
* owner and co-admin seats are not changed here (owner tools / co-admin tools);
* changing someone's *level* (base role) needs ``people.manage`` (owner or
  co-admin) and keeps the last-manager safeguard;
* nobody can give a position carrying a permission they don't hold;
* nobody changes their own position;
* every change is written to the organization's audit log.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.positions import (
    DEFAULT_POSITION_FOR_ROLE,
    PERMISSION_LABELS,
    TEMPLATES,
    Permission,
    Position,
    Template,
    position_for,
    template_for,
)
from app.db.enums import ADMIN_ROLES, MembershipRole, MembershipStatus
from app.db.models import AuditLog, Organization, OrganizationMembership, User


class PositionInvalid(Exception):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class PositionTargetNotFound(Exception):
    pass


def effective_position(organization: Organization, membership: OrganizationMembership) -> Position:
    return position_for(template_for(organization), membership.role, membership.position_key)


def position_fields(organization: Organization, role: MembershipRole, position_key: str | None) -> dict[str, Any]:
    position = position_for(template_for(organization), role, position_key)
    return {"position_key": position.key, "position_label": position.label}


def membership_permissions(organization: Organization, membership: OrganizationMembership) -> frozenset[Permission]:
    return effective_position(organization, membership).permissions


def catalog() -> dict[str, Any]:
    return {
        "templates": [template.as_dict() for template in TEMPLATES.values()],
        "permissions": [{"key": p.value, "label": label} for p, label in PERMISSION_LABELS.items()],
    }


def organization_positions(database: Session, organization: Organization) -> dict[str, Any]:
    template = template_for(organization)
    rows = database.execute(
        select(OrganizationMembership.role, OrganizationMembership.position_key, func.count(OrganizationMembership.id))
        .where(
            OrganizationMembership.organization_id == organization.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
        .group_by(OrganizationMembership.role, OrganizationMembership.position_key)
    ).all()
    counts: dict[str, int] = {}
    for role, key, count in rows:
        effective = position_for(template, role, key).key
        counts[effective] = counts.get(effective, 0) + int(count)
    return {
        "template": {**template.as_dict(), "is_default": organization.template_key is None},
        "positions": [{**p.as_dict(), "member_count": counts.get(p.key, 0)} for p in template.positions],
        "available_templates": [
            {"key": t.key, "label": t.label, "description": t.description} for t in TEMPLATES.values()
        ],
        "permissions": [{"key": p.value, "label": label} for p, label in PERMISSION_LABELS.items()],
    }


def _audit(database: Session, organization_id: int, actor: User, action: str, entity_id: Any, details: dict) -> None:
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor.id,
            action=action,
            entity_type="ORGANIZATION_MEMBERSHIP" if action.startswith("POSITION") else "ORGANIZATION",
            entity_id=str(entity_id),
            details=details,
        )
    )


def set_template(database: Session, organization: Organization, actor: User, template_key: str) -> dict[str, Any]:
    if template_key not in TEMPLATES:
        raise PositionInvalid("Unknown template", status_code=422)
    previous = template_for(organization).key
    organization.template_key = template_key
    new_template = TEMPLATES[template_key]
    # Positions that don't exist in the new template fall back to the role default.
    moved = 0
    for membership in database.scalars(
        select(OrganizationMembership).where(OrganizationMembership.organization_id == organization.id)
    ).all():
        if membership.position_key and new_template.position(membership.position_key) is None:
            membership.position_key = DEFAULT_POSITION_FOR_ROLE[membership.role]
            moved += 1
    _audit(database, organization.id, actor, "TEMPLATE_CHANGED", organization.id, {"from": previous, "to": template_key, "positions_reset": moved})
    database.commit()
    return organization_positions(database, organization)


def validate_assignable(
    template: Template,
    actor_membership: OrganizationMembership,
    actor_organization: Organization,
    position_key: str,
) -> Position:
    """Shared by position changes and invitations."""
    position = template.position(position_key)
    if position is None:
        raise PositionInvalid(f"'{position_key}' is not a position in this workspace", status_code=422)
    if not position.assignable:
        raise PositionInvalid("Owner and co-admin seats are managed from the owner and co-admin tools")
    actor_permissions = membership_permissions(actor_organization, actor_membership)
    if not position.permissions <= actor_permissions:
        raise PositionInvalid("You can't give a position with more permissions than you have", status_code=403)
    return position


def set_position(
    database: Session,
    organization: Organization,
    actor_membership: OrganizationMembership,
    actor: User,
    membership_id: int,
    position_key: str,
) -> OrganizationMembership:
    from app.services.organizations import (
        OrganizationConflict,
        OrganizationForbidden,
        set_membership_role,
    )

    target = database.get(OrganizationMembership, membership_id)
    if target is None or target.organization_id != organization.id:
        raise PositionTargetNotFound
    if target.user_id == actor.id:
        raise PositionInvalid("You can't change your own position", status_code=403)
    if target.status != MembershipStatus.ACTIVE:
        raise PositionInvalid("Reactivate this member before changing their position")
    if target.role in ADMIN_ROLES:
        raise PositionInvalid("Owner and co-admin seats are managed from the owner and co-admin tools")
    template = template_for(organization)
    position = validate_assignable(template, actor_membership, organization, position_key)
    actor_is_admin = actor_membership.role in ADMIN_ROLES
    changes_level = position.base_role != target.role
    touches_managers = MembershipRole.MANAGER in (position.base_role, target.role)
    if (changes_level or touches_managers) and not actor_is_admin:
        raise PositionInvalid("Only the owner or a co-admin can change someone's level or a manager's position", status_code=403)
    previous = position_for(template, target.role, target.position_key).key
    if changes_level:
        try:
            target = set_membership_role(database, target, actor, position.base_role)
        except OrganizationConflict as error:
            raise PositionInvalid("The workspace needs at least one active manager") from error
        except OrganizationForbidden as error:
            raise PositionInvalid("That change is not allowed", status_code=403) from error
    target.position_key = position.key
    _audit(database, organization.id, actor, "POSITION_CHANGED", target.id, {"from": previous, "to": position.key})
    database.commit()
    database.refresh(target)
    return target
