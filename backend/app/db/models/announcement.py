from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime


class Announcement(TimestampMixin, Base):
    __tablename__ = "announcements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_announcements_creator_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')",
            name="status_valid",
        ),
        CheckConstraint(
            "category IN ('GENERAL', 'MAINTENANCE', 'SAFETY', 'EVENT', 'FACILITY', 'POLICY')",
            name="category_valid",
        ),
        CheckConstraint(
            "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')",
            name="audience_valid",
        ),
        Index(
            "ix_announcements_org_status_published",
            "organization_id",
            "status",
            "published_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="DRAFT", server_default="DRAFT"
    )
    category: Mapped[str] = mapped_column(
        String(24), nullable=False, default="GENERAL", server_default="GENERAL"
    )
    audience: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ALL", server_default="ALL"
    )
    is_pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_user_id])
    organization: Mapped["Organization"] = relationship(
        back_populates="announcements"
    )
