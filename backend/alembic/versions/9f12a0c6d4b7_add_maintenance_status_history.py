"""add maintenance request status history

Revision ID: 9f12a0c6d4b7
Revises: 78bd12a04f63
Create Date: 2026-10-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "9f12a0c6d4b7"
down_revision: Union[str, None] = "78bd12a04f63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_statuses = ("OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED")


def upgrade() -> None:
    op.create_table(
        "maintenance_request_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("maintenance_request_id", sa.Integer(), nullable=False),
        sa.Column(
            "previous_status",
            sa.Enum(
                *_statuses,
                name="maintenance_status_history_previous",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column(
            "new_status",
            sa.Enum(
                *_statuses,
                name="maintenance_status_history_new",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_maintenance_request_status_history_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "maintenance_request_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_maintenance_status_history_request_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_maintenance_status_history_actor_membership",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_maintenance_status_history_request_created",
        "maintenance_request_status_history",
        ["organization_id", "maintenance_request_id", "created_at"],
        unique=False,
    )
    op.execute(
        sa.text(
            "INSERT INTO maintenance_request_status_history "
            "(organization_id, maintenance_request_id, previous_status, new_status, "
            "actor_user_id, note, created_at) "
            "SELECT organization_id, id, NULL, status, created_by, "
            "'Status snapshot recorded by migration 9f12a0c6d4b7', created_at "
            "FROM maintenance_requests"
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_maintenance_status_history_request_created",
        table_name="maintenance_request_status_history",
    )
    op.drop_table("maintenance_request_status_history")
