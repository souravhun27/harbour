from datetime import datetime

from sqlalchemy import (
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import Priority, RequestStatus


class MaintenanceIssue(TimestampMixin, Base):
    """An individual sub-issue within a maintenance complaint/request."""

    __tablename__ = "maintenance_issues"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "id", name="uq_maintenance_issues_organization_id"
        ),
        ForeignKeyConstraint(
            ["organization_id", "maintenance_request_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_maintenance_issues_request",
            ondelete="CASCADE",
        ),
        Index("ix_maintenance_issues_request", "maintenance_request_id"),
        Index("ix_maintenance_issues_status", "status"),
        Index("ix_maintenance_issues_org_req", "organization_id", "maintenance_request_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    maintenance_request_id: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[Priority] = mapped_column(
        SAEnum(
            Priority,
            name="maintenance_issue_priority",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=Priority.MEDIUM,
        server_default=Priority.MEDIUM.value,
    )
    status: Mapped[RequestStatus] = mapped_column(
        SAEnum(
            RequestStatus,
            name="maintenance_issue_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=RequestStatus.OPEN,
        server_default=RequestStatus.OPEN.value,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    resolved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    request: Mapped["MaintenanceRequest"] = relationship(
        back_populates="issues",
        foreign_keys=[maintenance_request_id],
    )
    resolved_by: Mapped["User | None"] = relationship(foreign_keys=[resolved_by_user_id])

