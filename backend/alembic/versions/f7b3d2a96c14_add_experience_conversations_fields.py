"""add experience dashboards, conversations and information fields

Revision ID: f7b3d2a96c14
Revises: e5a8c1f09b72
Create Date: 2026-11-05

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7b3d2a96c14"
down_revision: Union[str, None] = "e5a8c1f09b72"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AUDIENCE = "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')"
OLD_CONTACT_CATEGORIES = (
    "category IN ('MANAGEMENT', 'RECEPTION', 'MAINTENANCE', 'SECURITY', "
    "'FACILITIES', 'HOSPITALITY', 'OTHER')"
)
NEW_CONTACT_CATEGORIES = (
    "category IN ('MANAGEMENT', 'RECEPTION', 'MAINTENANCE', 'SECURITY', "
    "'FACILITIES', 'HOSPITALITY', 'EMERGENCY', 'MEDICAL', 'HOUSEKEEPING', 'OTHER')"
)


def _timestamps() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    with op.batch_alter_table("organization_contacts") as batch_op:
        batch_op.add_column(sa.Column("location", sa.String(length=500), nullable=True))
        batch_op.add_column(
            sa.Column("audience", sa.String(length=16), server_default="ALL", nullable=False)
        )
        batch_op.drop_constraint("ck_organization_contacts_category_valid", type_="check")
        batch_op.create_check_constraint("category_valid", NEW_CONTACT_CATEGORIES)
        batch_op.create_check_constraint("audience_valid", AUDIENCE)

    with op.batch_alter_table("organization_information_sections") as batch_op:
        batch_op.add_column(
            sa.Column("audience", sa.String(length=16), server_default="ALL", nullable=False)
        )
        batch_op.create_check_constraint("audience_valid", AUDIENCE)

    op.create_table(
        "organization_experience_configs",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("preset", sa.String(length=24), server_default="other", nullable=False),
        sa.Column("labels", sa.JSON(), nullable=False),
        sa.Column("disabled_features", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name=op.f("fk_organization_experience_configs_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"], ["users.id"],
            name="fk_organization_experience_configs_updated_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("organization_id", name="pk_organization_experience_configs"),
    )
    op.create_table(
        "dashboard_layouts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("draft", sa.JSON(), nullable=False),
        sa.Column("published", sa.JSON(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "role IN ('RESIDENT', 'STAFF', 'MANAGER')", name="ck_dashboard_layouts_role_valid"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_dashboard_layouts_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dashboard_layouts"),
        sa.UniqueConstraint("organization_id", "role", name="uq_dashboard_layouts_org_role"),
    )
    op.create_table(
        "user_dashboard_preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("layout", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_user_dashboard_preferences_membership",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_dashboard_preferences"),
        sa.UniqueConstraint(
            "organization_id", "user_id", name="uq_user_dashboard_preferences_org_user"
        ),
    )
    op.create_table(
        "information_field_definitions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=60), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("field_type", sa.String(length=16), nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("audience", sa.String(length=16), server_default="ALL", nullable=False),
        sa.Column("display_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(AUDIENCE, name="ck_information_field_definitions_audience_valid"),
        sa.CheckConstraint(
            "field_type IN ('SHORT_TEXT', 'LONG_TEXT', 'PHONE', 'EMAIL', 'URL', 'BOOLEAN', 'DATE')",
            name="ck_information_field_definitions_field_type_valid",
        ),
        sa.CheckConstraint(
            "display_order >= 0",
            name="ck_information_field_definitions_display_order_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_information_field_definitions_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_information_field_definitions"),
        sa.UniqueConstraint("organization_id", "key", name="uq_information_field_definitions_org_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_information_field_definitions_org_id"),
    )
    op.create_table(
        "information_field_values",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("field_id", sa.Integer(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_information_field_values_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "field_id"],
            ["information_field_definitions.organization_id", "information_field_definitions.id"],
            name="fk_information_field_values_definition",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_information_field_values"),
        sa.UniqueConstraint("organization_id", "field_id", name="uq_information_field_values_org_field"),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("resident_user_id", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="OPEN", nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_user_id", sa.Integer(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("status IN ('OPEN', 'RESOLVED')", name="ck_conversations_status_valid"),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_conversations_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "resident_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_conversations_resident_membership",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_user_id"], ["users.id"],
            name="fk_conversations_resolved_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversations"),
        sa.UniqueConstraint("organization_id", "id", name="uq_conversations_org_id"),
    )
    op.create_index(
        "ix_conversations_org_status_activity",
        "conversations",
        ["organization_id", "status", "last_message_at"],
    )
    op.create_index(
        "ix_conversations_resident",
        "conversations",
        ["organization_id", "resident_user_id", "last_message_at"],
    )
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("sender_user_id", sa.Integer(), nullable=False),
        sa.Column("from_resident", sa.Boolean(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_conversation_messages_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            name="fk_conversation_messages_conversation",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sender_user_id"], ["users.id"],
            name="fk_conversation_messages_sender_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_conversation_messages"),
    )
    op.create_index(
        "ix_conversation_messages_conversation",
        "conversation_messages",
        ["conversation_id", "id"],
    )
    op.create_table(
        "conversation_reads",
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("last_read_message_id", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"],
            name="fk_conversation_reads_conversation_id_conversations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_conversation_reads_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("conversation_id", "user_id", name="pk_conversation_reads"),
    )


def downgrade() -> None:
    op.drop_table("conversation_reads")
    op.drop_index("ix_conversation_messages_conversation", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_conversations_resident", table_name="conversations")
    op.drop_index("ix_conversations_org_status_activity", table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("information_field_values")
    op.drop_table("information_field_definitions")
    op.drop_table("user_dashboard_preferences")
    op.drop_table("dashboard_layouts")
    op.drop_table("organization_experience_configs")

    with op.batch_alter_table("organization_information_sections") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_organization_information_sections_audience_valid"), type_="check"
        )
        batch_op.drop_column("audience")

    with op.batch_alter_table("organization_contacts") as batch_op:
        batch_op.drop_constraint(op.f("ck_organization_contacts_audience_valid"), type_="check")
        batch_op.drop_constraint(op.f("ck_organization_contacts_category_valid"), type_="check")
        batch_op.create_check_constraint("category_valid", OLD_CONTACT_CATEGORIES)
        batch_op.drop_column("audience")
        batch_op.drop_column("location")
