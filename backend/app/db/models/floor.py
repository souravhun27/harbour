from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Floor(TimestampMixin, Base):
    """A floor/level within a building, optionally under a block."""

    __tablename__ = "floors"
    __table_args__ = (
        UniqueConstraint(
            "building_id", "block_id", "floor_number",
            name="uq_floors_building_block_number",
        ),
        Index("ix_floors_organization_id", "organization_id"),
        Index("ix_floors_building_id", "building_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False
    )
    block_id: Mapped[int | None] = mapped_column(
        ForeignKey("blocks.id", ondelete="CASCADE"), nullable=True
    )
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False)
    floor_label: Mapped[str | None] = mapped_column(
        String(80), nullable=True,
        doc="Optional human-readable label, e.g. 'Ground Floor' or 'Basement 1'"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )

    # Relationships
    organization: Mapped["Organization"] = relationship(back_populates="floors")
    building: Mapped["Building"] = relationship(back_populates="floors")
    block: Mapped["Block | None"] = relationship(back_populates="floors")
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="floor", passive_deletes="all",
        foreign_keys="Room.floor_id",
    )

