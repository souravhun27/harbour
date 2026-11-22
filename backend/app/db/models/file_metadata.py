from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class FileMetadata(Base):
    __tablename__ = "file_metadata"
    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="size_nonnegative"),
        CheckConstraint(
            "(resource_type IS NULL AND resource_id IS NULL) OR "
            "(resource_type = 'MAINTENANCE_REQUEST' AND resource_id IS NOT NULL)",
            name="resource_reference_valid",
        ),
        ForeignKeyConstraint(
            ["organization_id", "resource_id"],
            ["maintenance_requests.organization_id", "maintenance_requests.id"],
            name="fk_file_metadata_maintenance_request",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "uploaded_by_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_file_metadata_uploader_membership",
            ondelete="RESTRICT",
        ),
        Index("ix_file_metadata_org_uploader", "organization_id", "uploaded_by_user_id"),
        Index(
            "ix_file_metadata_org_resource_created",
            "organization_id",
            "resource_type",
            "resource_id",
            "created_at",
        ),
        Index(
            "uq_file_metadata_resource_checksum",
            "organization_id",
            "resource_type",
            "resource_id",
            "checksum_sha256",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(40))
    resource_id: Mapped[int | None] = mapped_column(nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )

    uploaded_by: Mapped["User | None"] = relationship(foreign_keys=[uploaded_by_user_id])
    organization: Mapped["Organization"] = relationship(back_populates="files")
