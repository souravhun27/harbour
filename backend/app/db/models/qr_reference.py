from datetime import datetime

from sqlalchemy import (
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime
from app.db.enums import QRTargetType


class QRReference(Base):
    __tablename__ = "qr_references"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_qr_references_creator_membership",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "image_storage_key",
            name="uq_qr_references_image_storage_key",
        ),
        Index("ix_qr_references_target", "organization_id", "target_type", "target_id"),
        Index(
            "uq_qr_references_active_target",
            "organization_id",
            "target_type",
            "target_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    target_type: Mapped[QRTargetType] = mapped_column(
        SAEnum(
            QRTargetType,
            name="qr_target_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    target_id: Mapped[int] = mapped_column(nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )
    image_storage_key: Mapped[str | None] = mapped_column(String(255))
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_user_id])
    organization: Mapped["Organization"] = relationship(back_populates="qr_references")
