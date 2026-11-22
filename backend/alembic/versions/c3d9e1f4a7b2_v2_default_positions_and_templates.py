"""v2 stage 2: default positions and organization templates.

Adds organizations.template_key, organization_memberships.position_key and
organization_invitations.position_key, and backfills them from today's data:
template from organization type, position from role
(OWNER → owner, ORGANIZATION_ADMIN → co_admin, MANAGER → manager,
STAFF → technician, RESIDENT → member).

Revision ID: c3d9e1f4a7b2
Revises: b7e2c4d1a9f3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d9e1f4a7b2"
down_revision: Union[str, None] = "b7e2c4d1a9f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TYPE_TEMPLATE = {"RESIDENTIAL": "residential", "HOSTEL": "hostel", "COWORKING": "office"}
_ROLE_POSITION = {
    "OWNER": "owner",
    "ORGANIZATION_ADMIN": "co_admin",
    "MANAGER": "manager",
    "STAFF": "technician",
    "RESIDENT": "member",
}


def upgrade() -> None:
    with op.batch_alter_table("organizations") as batch:
        batch.add_column(sa.Column("template_key", sa.String(length=30), nullable=True))
    with op.batch_alter_table("organization_memberships") as batch:
        batch.add_column(sa.Column("position_key", sa.String(length=40), nullable=True))
    with op.batch_alter_table("organization_invitations") as batch:
        batch.add_column(sa.Column("position_key", sa.String(length=40), nullable=True))

    connection = op.get_bind()
    organizations = sa.table(
        "organizations",
        sa.column("organization_type", sa.String),
        sa.column("template_key", sa.String),
    )
    for org_type, template in _TYPE_TEMPLATE.items():
        connection.execute(
            organizations.update()
            .where(organizations.c.organization_type == org_type)
            .values(template_key=template)
        )
    connection.execute(
        organizations.update().where(organizations.c.template_key.is_(None)).values(template_key="general")
    )
    for table_name in ("organization_memberships", "organization_invitations"):
        table = sa.table(table_name, sa.column("role", sa.String), sa.column("position_key", sa.String))
        for role, position in _ROLE_POSITION.items():
            connection.execute(table.update().where(table.c.role == role).values(position_key=position))


def downgrade() -> None:
    with op.batch_alter_table("organization_invitations") as batch:
        batch.drop_column("position_key")
    with op.batch_alter_table("organization_memberships") as batch:
        batch.drop_column("position_key")
    with op.batch_alter_table("organizations") as batch:
        batch.drop_column("template_key")
