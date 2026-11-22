"""WP1: building hierarchy — buildings, blocks, floors, room FK columns

Revision ID: c1a2b3d4e5f6
Revises: b1e4f892c5d1
Create Date: 2026-11-02

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c1a2b3d4e5f6"
down_revision: Union[str, None] = "b1e4f892c5d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── buildings ──────────────────────────────────────────────────────────────
    op.create_table(
        "buildings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("address", sa.String(length=400), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_buildings_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_buildings")),
        sa.UniqueConstraint(
            "organization_id", "code", name="uq_buildings_organization_code"
        ),
    )
    op.create_index(
        op.f("ix_buildings_organization_id"), "buildings", ["organization_id"], unique=False
    )

    # ── blocks ─────────────────────────────────────────────────────────────────
    op.create_table(
        "blocks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
            name=op.f("fk_blocks_building_id_buildings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_blocks_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_blocks")),
        sa.UniqueConstraint("building_id", "code", name="uq_blocks_building_code"),
    )
    op.create_index(
        op.f("ix_blocks_organization_id"), "blocks", ["organization_id"], unique=False
    )
    op.create_index(
        op.f("ix_blocks_building_id"), "blocks", ["building_id"], unique=False
    )

    # ── floors ─────────────────────────────────────────────────────────────────
    op.create_table(
        "floors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("block_id", sa.Integer(), nullable=True),
        sa.Column("floor_number", sa.Integer(), nullable=False),
        sa.Column("floor_label", sa.String(length=80), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["block_id"],
            ["blocks.id"],
            name=op.f("fk_floors_block_id_blocks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["buildings.id"],
            name=op.f("fk_floors_building_id_buildings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_floors_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_floors")),
        sa.UniqueConstraint(
            "building_id", "block_id", "floor_number",
            name="uq_floors_building_block_number",
        ),
    )
    op.create_index(
        op.f("ix_floors_organization_id"), "floors", ["organization_id"], unique=False
    )
    op.create_index(
        op.f("ix_floors_building_id"), "floors", ["building_id"], unique=False
    )

    # ── rooms: add hierarchy FK columns (nullable, backward-compatible) ────────
    # Use raw ADD COLUMN — SQLite supports this without recreating the table.
    # FK enforcement for these nullable columns is handled at the application layer.
    op.add_column(
        "rooms",
        sa.Column("building_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "rooms",
        sa.Column("block_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "rooms",
        sa.Column("floor_id", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("rooms") as batch_op:
        batch_op.drop_column("floor_id")
        batch_op.drop_column("block_id")
        batch_op.drop_column("building_id")

    op.drop_index(op.f("ix_floors_building_id"), table_name="floors")
    op.drop_index(op.f("ix_floors_organization_id"), table_name="floors")
    op.drop_table("floors")

    op.drop_index(op.f("ix_blocks_building_id"), table_name="blocks")
    op.drop_index(op.f("ix_blocks_organization_id"), table_name="blocks")
    op.drop_table("blocks")

    op.drop_index(op.f("ix_buildings_organization_id"), table_name="buildings")
    op.drop_table("buildings")
