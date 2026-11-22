from datetime import datetime

from sqlalchemy import (
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "recipient_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_notifications_recipient_membership",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_notifications_recipient_created",
            "recipient_user_id",
            "created_at",
        ),
        Index(
            "ix_notifications_org_recipient_created",
            "organization_id",
            "recipient_user_id",
            "created_at",
        ),
        Index(
            "ix_notifications_org_recipient_read_created",
            "organization_id",
            "recipient_user_id",
            "read_at",
            "created_at",
        ),
        Index(
            "uq_notifications_event_key",
            "event_key",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    notification_type: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    event_key: Mapped[str | None] = mapped_column(String(255))
    resource_type: Mapped[str | None] = mapped_column(String(40))
    resource_id: Mapped[int | None] = mapped_column()
    destination: Mapped[str | None] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )

    recipient: Mapped["User"] = relationship(foreign_keys=[recipient_user_id])
    organization: Mapped["Organization | None"] = relationship(
        back_populates="notifications"
    )
