from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import BookingStatus


class RoomBooking(TimestampMixin, Base):
    __tablename__ = "room_bookings"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "id", name="uq_room_bookings_organization_id"
        ),
        ForeignKeyConstraint(
            ["organization_id", "room_id"],
            ["rooms.organization_id", "rooms.id"],
            name="fk_room_bookings_room_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "booked_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_room_bookings_user_membership",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_room_bookings_reviewer_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint("start_at < end_at", name="time_range_valid"),
        CheckConstraint(
            "attendee_count IS NULL OR attendee_count > 0",
            name="attendee_count_positive",
        ),
        Index("ix_room_bookings_org_room_start", "organization_id", "room_id", "start_at"),
        Index("ix_room_bookings_org_status_start", "organization_id", "status", "start_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    room_id: Mapped[int] = mapped_column(nullable=False)
    booked_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    start_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    purpose: Mapped[str | None] = mapped_column(Text)
    attendee_count: Mapped[int | None] = mapped_column()
    status: Mapped[BookingStatus] = mapped_column(
        SAEnum(
            BookingStatus,
            name="booking_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=BookingStatus.PENDING,
        server_default=BookingStatus.PENDING.value,
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    decision_reason: Mapped[str | None] = mapped_column(Text)

    room: Mapped["Room"] = relationship(
        back_populates="bookings",
        primaryjoin="and_(Room.id == foreign(RoomBooking.room_id), "
        "Room.organization_id == RoomBooking.organization_id)",
        foreign_keys="RoomBooking.room_id",
    )
    booked_by: Mapped["User"] = relationship(foreign_keys=[booked_by_user_id])
    reviewed_by: Mapped["User | None"] = relationship(foreign_keys=[reviewed_by_user_id])
    organization: Mapped["Organization"] = relationship(back_populates="bookings")
    history: Mapped[list["RoomBookingStatusHistory"]] = relationship(
        back_populates="booking",
        order_by="(RoomBookingStatusHistory.created_at, RoomBookingStatusHistory.id)",
        passive_deletes="all",
    )

    @validates("attendee_count")
    def validate_attendee_count(self, _key: str, value: int | None) -> int | None:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
        ):
            raise ValueError("Attendee count must be a positive integer")
        return value


class RoomBookingStatusHistory(Base):
    __tablename__ = "room_booking_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "booking_id"],
            ["room_bookings.organization_id", "room_bookings.id"],
            name="fk_room_booking_history_booking_organization",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_room_booking_history_actor_membership",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_room_booking_status_history_booking_created",
            "organization_id",
            "booking_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    booking_id: Mapped[int] = mapped_column(nullable=False)
    previous_status: Mapped[BookingStatus | None] = mapped_column(
        SAEnum(
            BookingStatus,
            name="room_booking_history_previous_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        )
    )
    new_status: Mapped[BookingStatus] = mapped_column(
        SAEnum(
            BookingStatus,
            name="room_booking_history_new_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )

    booking: Mapped["RoomBooking"] = relationship(back_populates="history")
    actor: Mapped["User"] = relationship()
