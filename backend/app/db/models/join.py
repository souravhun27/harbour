"""Resident join codes (Harbour v2 joining).

A manager prints or shares a **join code** for a building (or the whole
organization). A new resident enters it, picks their flat and creates an
account; that makes a **join request** a manager in charge of that place must
approve before the person gets any access. Codes can be switched off or expire.
"""

from datetime import datetime

from sqlalchemy import Boolean, Enum as SAEnum, ForeignKey, Index, Integer, String, text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import JoinRequestStatus


class JoinCode(TimestampMixin, Base):
    __tablename__ = "join_codes"
    __table_args__ = (Index("ix_join_codes_org", "organization_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    # NULL = any building of the organization.
    building_id: Mapped[int | None] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    uses: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class JoinRequest(TimestampMixin, Base):
    __tablename__ = "join_requests"
    __table_args__ = (
        Index("ix_join_requests_org_status", "organization_id", "status"),
        Index(
            "uq_join_requests_pending_user",
            "organization_id",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'PENDING'"),
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    join_code_id: Mapped[int | None] = mapped_column(ForeignKey("join_codes.id", ondelete="SET NULL"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[JoinRequestStatus] = mapped_column(
        SAEnum(
            JoinRequestStatus,
            name="join_request_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
            length=20,
        ),
        nullable=False,
        default=JoinRequestStatus.PENDING,
        server_default=JoinRequestStatus.PENDING.value,
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
