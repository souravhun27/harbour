"""v2 stage 3: building / floor / common-area scopes for managers and staff.

No backfill: a membership without scope rows covers the whole organization,
which is exactly how every existing member works today.

Revision ID: d5f2a8c1e6b4
Revises: c3d9e1f4a7b2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "d5f2a8c1e6b4"
down_revision: Union[str, None] = "c3d9e1f4a7b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "membership_scopes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("membership_id", sa.Integer(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("COMMON_AREAS", "BUILDING", "FLOOR", name="scope_kind", native_enum=False, create_constraint=True, length=20),
            nullable=False,
        ),
        sa.Column("building_id", sa.Integer(), nullable=True),
        sa.Column("floor_id", sa.Integer(), nullable=True),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_membership_scopes_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["membership_id"], ["organization_memberships.id"], name=op.f("fk_membership_scopes_membership_id_organization_memberships"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], name=op.f("fk_membership_scopes_building_id_buildings"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["floor_id"], ["floors.id"], name=op.f("fk_membership_scopes_floor_id_floors"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_scopes")),
    )
    op.create_index("ix_membership_scopes_membership", "membership_scopes", ["membership_id"])
    op.create_index("ix_membership_scopes_org", "membership_scopes", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_membership_scopes_org", table_name="membership_scopes")
    op.drop_index("ix_membership_scopes_membership", table_name="membership_scopes")
    op.drop_table("membership_scopes")
