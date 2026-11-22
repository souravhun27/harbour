from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, TimestampMixin
from app.db.enums import RoomType


class Room(TimestampMixin, Base):
    __tablename__ = "rooms"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_rooms_organization_id"),
        UniqueConstraint("organization_id", "name", name="uq_rooms_organization_name"),
        CheckConstraint(
            "(room_type != 'ACCOMMODATION' OR capacity IS NOT NULL) "
            "AND (capacity IS NULL OR capacity > 0)",
            name="capacity_valid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    # Optional building hierarchy FKs (all nullable for backward compatibility)
    building_id: Mapped[int | None] = mapped_column(
        ForeignKey("buildings.id", ondelete="SET NULL"), nullable=True
    )
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="SET NULL"), nullable=True
    )
    floor_id: Mapped[int | None] = mapped_column(
        ForeignKey("floors.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    room_type: Mapped[RoomType] = mapped_column(
        SAEnum(
            RoomType,
            name="room_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text)
    capacity: Mapped[int | None] = mapped_column(Integer)
    amenities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_bookable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )

    assets: Mapped[list["Asset"]] = relationship(
        back_populates="room",
        primaryjoin="and_(Room.id == foreign(Asset.room_id), "
        "Room.organization_id == Asset.organization_id)",
        foreign_keys="Asset.room_id",
        passive_deletes="all",
    )
    bookings: Mapped[list["RoomBooking"]] = relationship(
        back_populates="room",
        primaryjoin="and_(Room.id == foreign(RoomBooking.room_id), "
        "Room.organization_id == RoomBooking.organization_id)",
        foreign_keys="RoomBooking.room_id",
        passive_deletes="all",
    )
    organization: Mapped["Organization"] = relationship(back_populates="rooms")
    building: Mapped["Building | None"] = relationship(
        back_populates="rooms", foreign_keys=[building_id]
    )
    block: Mapped["Block | None"] = relationship(
        back_populates="rooms", foreign_keys=[block_id]
    )
    floor: Mapped["Floor | None"] = relationship(
        back_populates="rooms", foreign_keys=[floor_id]
    )

    @validates("capacity")
    def validate_capacity(self, _key: str, value: int | None) -> int | None:
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
        ):
            raise ValueError("Room capacity must be a positive integer")
        return value
