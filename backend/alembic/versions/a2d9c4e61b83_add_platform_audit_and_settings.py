"""add platform audit logs and platform settings

Revision ID: a2d9c4e61b83
Revises: f7b3d2a96c14
Create Date: 2026-11-20

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2d9c4e61b83"
down_revision: Union[str, None] = "f7b3d2a96c14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("entity_id", sa.String(length=80), nullable=False),
        sa.Column("target_organization_id", sa.Integer(), nullable=True),
        sa.Column("target_user_id", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(length=10), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('SUCCESS', 'FAILURE')",
            name=op.f("ck_platform_audit_logs_outcome_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_platform_audit_logs_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_organization_id"],
            ["organizations.id"],
            name=op.f("fk_platform_audit_logs_target_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.id"],
            name=op.f("fk_platform_audit_logs_target_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_audit_logs")),
    )
    op.create_index("ix_platform_audit_logs_created", "platform_audit_logs", ["created_at"])
    op.create_index(
        "ix_platform_audit_logs_actor_created",
        "platform_audit_logs",
        ["actor_user_id", "created_at"],
    )
    op.create_index(
        "ix_platform_audit_logs_action_created",
        "platform_audit_logs",
        ["action", "created_at"],
    )
    op.create_index(
        "ix_platform_audit_logs_org_created",
        "platform_audit_logs",
        ["target_organization_id", "created_at"],
    )
    op.create_index(
        "ix_platform_audit_logs_user_created",
        "platform_audit_logs",
        ["target_user_id", "created_at"],
    )
    op.create_index(
        "ix_platform_audit_logs_outcome_created",
        "platform_audit_logs",
        ["outcome", "created_at"],
    )

    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=op.f("fk_platform_settings_updated_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_platform_settings")),
    )


def downgrade() -> None:
    op.drop_table("platform_settings")
    for name in (
        "ix_platform_audit_logs_outcome_created",
        "ix_platform_audit_logs_user_created",
        "ix_platform_audit_logs_org_created",
        "ix_platform_audit_logs_action_created",
        "ix_platform_audit_logs_actor_created",
        "ix_platform_audit_logs_created",
    ):
        op.drop_index(name, table_name="platform_audit_logs")
    op.drop_table("platform_audit_logs")
