"""Add ORGANIZATION_ADMIN to MembershipRole enum and support multiple Organization Admins

Revision ID: e3c4d5e6f7a8
Revises: d2b3c4e5f6a7
Create Date: 2026-11-12

Widens the role CHECK constraints on organization memberships and invitations.
Uses Alembic batch mode so SQLite tables are rebuilt with all existing
constraints and indexes preserved (env.py disables foreign key enforcement for
the rebuild and verifies integrity afterwards).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3c4d5e6f7a8"
down_revision: Union[str, None] = "d2b3c4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_ROLES = "role IN ('RESIDENT', 'STAFF', 'MANAGER')"
NEW_ROLES = "role IN ('RESIDENT', 'STAFF', 'MANAGER', 'ORGANIZATION_ADMIN')"

TABLES = (
    ("organization_memberships", "membership_role"),
    ("organization_invitations", "invitation_role"),
)


def _constraint_sql(table: str, name: str) -> str | None:
    bind = op.get_bind()
    for constraint in sa.inspect(bind).get_check_constraints(table):
        if constraint.get("name") == name:
            return constraint.get("sqltext") or ""
    return None


def _replace_role_check(
    table: str, short_name: str, expression: str, length: int
) -> None:
    full_name = f"ck_{table}_{short_name}"
    existing = _constraint_sql(table, full_name)
    with op.batch_alter_table(table) as batch_op:
        # The role column must hold "ORGANIZATION_ADMIN" (18 characters); strict
        # databases such as PostgreSQL enforce VARCHAR lengths.
        batch_op.alter_column(
            "role", existing_type=sa.String(), type_=sa.String(length), existing_nullable=False
        )
        if existing is not None and existing.replace(" ", "") == expression.replace(" ", ""):
            return
        if existing is not None:
            batch_op.drop_constraint(op.f(full_name), type_="check")
        batch_op.create_check_constraint(short_name, expression)


def upgrade() -> None:
    for table, short_name in TABLES:
        _replace_role_check(table, short_name, NEW_ROLES, 18)


def downgrade() -> None:
    # Organization admins have no equivalent in the previous schema; demote them
    # to managers (the closest privilege level) and expire their pending invites.
    op.execute(
        "UPDATE organization_memberships SET role = 'MANAGER' "
        "WHERE role = 'ORGANIZATION_ADMIN'"
    )
    op.execute(
        "UPDATE organization_invitations SET role = 'MANAGER', status = "
        "CASE WHEN status = 'PENDING' THEN 'REVOKED' ELSE status END "
        "WHERE role = 'ORGANIZATION_ADMIN'"
    )
    for table, short_name in TABLES:
        _replace_role_check(table, short_name, OLD_ROLES, 8)
