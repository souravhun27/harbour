from datetime import datetime

from sqlalchemy import (
    Enum as SAEnum,
    ForeignKey,
    Index,
    JSON,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import InvitationStatus, MembershipRole


class OrganizationInvitation(TimestampMixin, Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        Index(
            "uq_invitations_pending_org_email",
            "organization_id",
            "email",
            unique=True,
            sqlite_where=text("status = 'PENDING'"),
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index("ix_invitations_org_created", "organization_id", "created_at"),
        Index("ix_invitations_org_email", "organization_id", "email"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[MembershipRole] = mapped_column(
        SAEnum(
            MembershipRole,
            name="invitation_role",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    status: Mapped[InvitationStatus] = mapped_column(
        SAEnum(
            InvitationStatus,
            name="invitation_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=InvitationStatus.PENDING,
        server_default=InvitationStatus.PENDING.value,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # v2 Stage 2: optional position to give on acceptance (base role = role).
    position_key: Mapped[str | None] = mapped_column(String(40))
    # v2 joining: everything the new member gets on acceptance, chosen up front.
    # ``area`` = {"whole_organization", "common_areas", "building_ids", "floor_ids"}
    # (managers and staff); ``team_id`` (staff); ``room_id`` = home flat (residents).
    full_name: Mapped[str | None] = mapped_column(String(160))
    area: Mapped[dict | None] = mapped_column(JSON)
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="SET NULL"))
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))
    invited_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    accepted_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revoked_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )

    organization: Mapped["Organization"] = relationship()
    invited_by: Mapped["User"] = relationship(foreign_keys=[invited_by_user_id])

    def __repr__(self) -> str:
        return f"OrganizationInvitation(id={self.id}, status={self.status})"
