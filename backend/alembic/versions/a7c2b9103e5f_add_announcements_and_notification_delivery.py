"""add announcement lifecycle and notification delivery fields

Revision ID: a7c2b9103e5f
Revises: c582bd71f4a9
Create Date: 2026-10-20

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "a7c2b9103e5f"
down_revision: Union[str, None] = "c582bd71f4a9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("announcements") as batch_op:
        batch_op.add_column(sa.Column("status", sa.String(length=16), nullable=True))
        batch_op.add_column(
            sa.Column(
                "category",
                sa.String(length=24),
                nullable=False,
                server_default="GENERAL",
            )
        )
        batch_op.add_column(
            sa.Column(
                "audience",
                sa.String(length=16),
                nullable=False,
                server_default="ALL",
            )
        )
        batch_op.add_column(
            sa.Column(
                "is_pinned",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("expires_at", UTCDateTime(), nullable=True))

    op.execute(
        "UPDATE announcements SET status = "
        "CASE WHEN published_at IS NULL THEN 'DRAFT' ELSE 'PUBLISHED' END "
        "WHERE status IS NULL"
    )

    with op.batch_alter_table("announcements") as batch_op:
        batch_op.alter_column(
            "status",
            existing_type=sa.String(length=16),
            nullable=False,
            server_default="DRAFT",
        )
        batch_op.create_check_constraint(
            "status_valid", "status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')"
        )
        batch_op.create_check_constraint(
            "category_valid",
            "category IN ('GENERAL', 'MAINTENANCE', 'SAFETY', 'EVENT', 'FACILITY', 'POLICY')",
        )
        batch_op.create_check_constraint(
            "audience_valid",
            "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')",
        )

    op.create_index(
        "ix_announcements_org_status_published",
        "announcements",
        ["organization_id", "status", "published_at", "id"],
    )

    with op.batch_alter_table("notifications") as batch_op:
        batch_op.add_column(sa.Column("event_key", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("resource_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("resource_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("destination", sa.String(length=180), nullable=True))

    op.create_index(
        "uq_notifications_event_key",
        "notifications",
        ["event_key"],
        unique=True,
    )
    op.create_index(
        "ix_notifications_org_recipient_read_created",
        "notifications",
        ["organization_id", "recipient_user_id", "read_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notifications_org_recipient_read_created",
        table_name="notifications",
    )
    op.drop_index("uq_notifications_event_key", table_name="notifications")
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.drop_column("destination")
        batch_op.drop_column("resource_id")
        batch_op.drop_column("resource_type")
        batch_op.drop_column("event_key")

    op.drop_index(
        "ix_announcements_org_status_published",
        table_name="announcements",
    )
    with op.batch_alter_table("announcements") as batch_op:
        batch_op.drop_constraint("audience_valid", type_="check")
        batch_op.drop_constraint("category_valid", type_="check")
        batch_op.drop_constraint("status_valid", type_="check")
        batch_op.drop_column("expires_at")
        batch_op.drop_column("is_pinned")
        batch_op.drop_column("audience")
        batch_op.drop_column("category")
        batch_op.drop_column("status")
