from sqlalchemy import Boolean, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Building(TimestampMixin, Base):
    """Physical building within an organization."""

    __tablename__ = "buildings"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "code", name="uq_buildings_organization_code"
        ),
        Index("ix_buildings_organization_id", "organization_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    address: Mapped[str | None] = mapped_column(String(400), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )

    # Relationships
    organization: Mapped["Organization"] = relationship(back_populates="buildings")
    blocks: Mapped[list["Block"]] = relationship(
        back_populates="building", passive_deletes="all"
    )
    floors: Mapped[list["Floor"]] = relationship(
        back_populates="building", passive_deletes="all"
    )
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="building", passive_deletes="all",
        foreign_keys="Room.building_id",
    )

