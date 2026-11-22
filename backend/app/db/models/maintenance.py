from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    and_,
    func,
    text,
)
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import AssignmentStatus, Priority, RequestSource, RequestStatus


class MaintenanceRequest(TimestampMixin, Base):
    __tablename__ = "maintenance_requests"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "id", name="uq_maintenance_requests_organization_id"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_maintenance_requests_creator_membership",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "room_id"],
            ["rooms.organization_id", "rooms.id"],
            name="fk_maintenance_requests_room_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "asset_id"],
            ["assets.organization_id", "assets.id"],
            name="fk_maintenance_requests_asset_organization",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_maintenance_requests_org_status_created",
            "organization_id",
            "status",
            "created_at",
        ),
        Index("ix_maintenance_requests_org_priority", "organization_id", "priority"),
        Index("ix_maintenance_requests_creator", "created_by"),
        # Member requests always have a creator; public QR reports have no
        # account and must carry the reporter's name instead.
        CheckConstraint(
            "(source = 'MEMBER' AND created_by IS NOT NULL) OR "
            "(source = 'PUBLIC_QR' AND created_by IS NULL AND reporter_name IS NOT NULL)",
            name="reporter_valid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    source: Mapped[RequestSource] = mapped_column(
        SAEnum(
            RequestSource,
            name="maintenance_request_source",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=RequestSource.MEMBER,
        server_default=RequestSource.MEMBER.value,
    )
    reporter_name: Mapped[str | None] = mapped_column(String(120))
    reporter_contact: Mapped[str | None] = mapped_column(String(320))
    # v2: secret ticket number a QR reporter uses to follow their report.
    public_tracking_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    room_id: Mapped[int | None] = mapped_column(nullable=True)
    asset_id: Mapped[int | None] = mapped_column(nullable=True)
    # v2 stage 4: the team this request was routed to (NULL = manager queue).
    team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[Priority] = mapped_column(
        SAEnum(
            Priority,
            name="maintenance_priority",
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
            name="maintenance_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=RequestStatus.OPEN,
        server_default=RequestStatus.OPEN.value,
    )
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    creator: Mapped["User | None"] = relationship(foreign_keys=[created_by])
    room: Mapped["Room | None"] = relationship(foreign_keys=[room_id])
    asset: Mapped["Asset | None"] = relationship(foreign_keys=[asset_id])
    assignments: Mapped[list["MaintenanceAssignment"]] = relationship(
        back_populates="request",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id
            == foreign(MaintenanceAssignment.maintenance_request_id),
            MaintenanceRequest.organization_id
            == MaintenanceAssignment.organization_id,
        ),
        foreign_keys=lambda: [MaintenanceAssignment.maintenance_request_id],
        passive_deletes="all",
    )
    work_notes: Mapped[list["WorkNote"]] = relationship(
        back_populates="request",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id == foreign(WorkNote.maintenance_request_id),
            MaintenanceRequest.organization_id == WorkNote.organization_id,
        ),
        foreign_keys=lambda: [WorkNote.maintenance_request_id],
        passive_deletes="all",
    )
    status_history: Mapped[list["MaintenanceRequestStatusHistory"]] = relationship(
        back_populates="request",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id
            == foreign(MaintenanceRequestStatusHistory.maintenance_request_id),
            MaintenanceRequest.organization_id
            == MaintenanceRequestStatusHistory.organization_id,
        ),
        foreign_keys=lambda: [
            MaintenanceRequestStatusHistory.maintenance_request_id
        ],
        order_by=lambda: MaintenanceRequestStatusHistory.created_at,
        passive_deletes="all",
    )
    issues: Mapped[list["MaintenanceIssue"]] = relationship(
        back_populates="request",
        primaryjoin="and_(MaintenanceRequest.id == foreign(MaintenanceIssue.maintenance_request_id), "
        "MaintenanceRequest.organization_id == MaintenanceIssue.organization_id)",
        foreign_keys="MaintenanceIssue.maintenance_request_id",
        order_by="MaintenanceIssue.id",
        passive_deletes="all",
    )
    organization: Mapped["Organization"] = relationship(
        back_populates="maintenance_requests"
    )


class MaintenanceAssignment(Base):
    __tablename__ = "maintenance_assignments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "id", name="uq_assignments_organization_id"
        ),
        ForeignKeyConstraint(
            ["organization_id", "maintenance_request_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_assignments_request_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_staff_membership_id"],
            ["organization_memberships.organization_id", "organization_memberships.id"],
            name="fk_assignments_staff_membership_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assigned_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_assignments_assigner_membership",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_assignments_current_request",
            "organization_id",
            "maintenance_request_id",
            unique=True,
            sqlite_where=text("ended_at IS NULL"),
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(
            "ix_assignments_org_staff_assigned_at",
            "organization_id",
            "assigned_staff_membership_id",
            "assigned_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    maintenance_request_id: Mapped[int] = mapped_column(nullable=False)
    assigned_staff_membership_id: Mapped[int] = mapped_column(nullable=False)
    # v2 stage 4: NULL when Harbour's routing auto-assigned the job.
    assigned_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[AssignmentStatus] = mapped_column(
        SAEnum(
            AssignmentStatus,
            name="assignment_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=AssignmentStatus.ACTIVE,
        server_default=AssignmentStatus.ACTIVE.value,
    )

    request: Mapped["MaintenanceRequest"] = relationship(
        back_populates="assignments",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id
            == foreign(MaintenanceAssignment.maintenance_request_id),
            MaintenanceRequest.organization_id
            == MaintenanceAssignment.organization_id,
        ),
        foreign_keys=lambda: [MaintenanceAssignment.maintenance_request_id],
    )
    staff_membership: Mapped["OrganizationMembership"] = relationship(
        foreign_keys=[assigned_staff_membership_id]
    )
    assigned_by: Mapped["User | None"] = relationship(foreign_keys=[assigned_by_user_id])
    organization: Mapped["Organization"] = relationship(
        back_populates="maintenance_assignments"
    )


class WorkNote(Base):
    __tablename__ = "work_notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "maintenance_request_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_work_notes_request_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "author_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_work_notes_author_membership",
            ondelete="RESTRICT",
        ),
        Index("ix_work_notes_request_created", "maintenance_request_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    maintenance_request_id: Mapped[int] = mapped_column(nullable=False)
    author_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )

    request: Mapped["MaintenanceRequest"] = relationship(
        back_populates="work_notes",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id == foreign(WorkNote.maintenance_request_id),
            MaintenanceRequest.organization_id == WorkNote.organization_id,
        ),
        foreign_keys=lambda: [WorkNote.maintenance_request_id],
    )
    author: Mapped["User"] = relationship(foreign_keys=[author_user_id])
    organization: Mapped["Organization"] = relationship(back_populates="work_notes")


class MaintenanceRequestStatusHistory(Base):
    __tablename__ = "maintenance_request_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "maintenance_request_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_maintenance_status_history_request_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_maintenance_status_history_actor_membership",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_maintenance_status_history_request_created",
            "organization_id",
            "maintenance_request_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    maintenance_request_id: Mapped[int] = mapped_column(nullable=False)
    previous_status: Mapped[RequestStatus | None] = mapped_column(
        SAEnum(
            RequestStatus,
            name="maintenance_status_history_previous",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        )
    )
    new_status: Mapped[RequestStatus] = mapped_column(
        SAEnum(
            RequestStatus,
            name="maintenance_status_history_new",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    actor_user_id: Mapped[int | None] = mapped_column(nullable=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )

    request: Mapped["MaintenanceRequest"] = relationship(
        back_populates="status_history",
        primaryjoin=lambda: and_(
            MaintenanceRequest.id
            == foreign(MaintenanceRequestStatusHistory.maintenance_request_id),
            MaintenanceRequest.organization_id
            == MaintenanceRequestStatusHistory.organization_id,
        ),
        foreign_keys=lambda: [
            MaintenanceRequestStatusHistory.maintenance_request_id
        ],
    )
