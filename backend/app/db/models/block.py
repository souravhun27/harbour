from sqlalchemy import Boolean, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Block(TimestampMixin, Base):
    """A wing or block within a building."""

    __tablename__ = "blocks"
    __table_args__ = (
        UniqueConstraint(
            "building_id", "code", name="uq_blocks_building_code"
        ),
        Index("ix_blocks_organization_id", "organization_id"),
        Index("ix_blocks_building_id", "building_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )

    # Relationships
    organization: Mapped["Organization"] = relationship(back_populates="blocks")
    building: Mapped["Building"] = relationship(back_populates="blocks")
    floors: Mapped[list["Floor"]] = relationship(
        back_populates="block", passive_deletes="all"
    )
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="block", passive_deletes="all",
        foreign_keys="Room.block_id",
    )

