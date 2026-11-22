from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UTCDateTime

AUDIENCE_CHECK = "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')"


class OrganizationExperienceConfig(TimestampMixin, Base):
    """Per-organization preset, terminology and feature switches."""

    __tablename__ = "organization_experience_configs"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    preset: Mapped[str] = mapped_column(
        String(24), nullable=False, default="other", server_default="other"
    )
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    disabled_features: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )


class DashboardLayout(TimestampMixin, Base):
    """Draft and published widget layout for one role in one organization."""

    __tablename__ = "dashboard_layouts"
    __table_args__ = (
        UniqueConstraint("organization_id", "role", name="uq_dashboard_layouts_org_role"),
        CheckConstraint("role IN ('RESIDENT', 'STAFF', 'MANAGER')", name="role_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    draft: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    published: Mapped[list | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class UserDashboardPreference(TimestampMixin, Base):
    """Personal overrides; never changes organization defaults."""

    __tablename__ = "user_dashboard_preferences"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "user_id", name="uq_user_dashboard_preferences_org_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_user_dashboard_preferences_membership",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(nullable=False)
    user_id: Mapped[int] = mapped_column(nullable=False)
    layout: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class InformationFieldDefinition(TimestampMixin, Base):
    __tablename__ = "information_field_definitions"
    __table_args__ = (
        UniqueConstraint("organization_id", "key", name="uq_information_field_definitions_org_key"),
        UniqueConstraint("organization_id", "id", name="uq_information_field_definitions_org_id"),
        CheckConstraint(AUDIENCE_CHECK, name="audience_valid"),
        CheckConstraint(
            "field_type IN ('SHORT_TEXT', 'LONG_TEXT', 'PHONE', 'EMAIL', 'URL', 'BOOLEAN', 'DATE')",
            name="field_type_valid",
        ),
        CheckConstraint("display_order >= 0", name="display_order_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    field_type: Mapped[str] = mapped_column(String(16), nullable=False)
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    audience: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ALL", server_default="ALL"
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )


class InformationFieldValue(TimestampMixin, Base):
    __tablename__ = "information_field_values"
    __table_args__ = (
        UniqueConstraint("organization_id", "field_id", name="uq_information_field_values_org_field"),
        ForeignKeyConstraint(
            ["organization_id", "field_id"],
            ["information_field_definitions.organization_id", "information_field_definitions.id"],
            name="fk_information_field_values_definition",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    field_id: Mapped[int] = mapped_column(nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_conversations_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "resident_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_conversations_resident_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('OPEN', 'RESOLVED')", name="status_valid"),
        Index("ix_conversations_org_status_activity", "organization_id", "status", "last_message_at"),
        Index("ix_conversations_resident", "organization_id", "resident_user_id", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    resident_user_id: Mapped[int] = mapped_column(nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="OPEN", server_default="OPEN"
    )
    last_message_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    resolved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            name="fk_conversation_messages_conversation",
            ondelete="RESTRICT",
        ),
        Index("ix_conversation_messages_conversation", "conversation_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    conversation_id: Mapped[int] = mapped_column(nullable=False)
    sender_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    from_resident: Mapped[bool] = mapped_column(Boolean, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class ConversationRead(Base):
    __tablename__ = "conversation_reads"

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="RESTRICT"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
    )
    last_read_message_id: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
