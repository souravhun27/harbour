"""add request-scoped file metadata and private QR image storage

Revision ID: d31f8b72c4a6
Revises: a7c2b9103e5f
Create Date: 2026-10-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d31f8b72c4a6"
down_revision: Union[str, None] = "a7c2b9103e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("file_metadata") as batch_op:
        batch_op.add_column(sa.Column("resource_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("resource_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("checksum_sha256", sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            "resource_reference_valid",
            "(resource_type IS NULL AND resource_id IS NULL) OR "
            "(resource_type = 'MAINTENANCE_REQUEST' AND resource_id IS NOT NULL)",
        )
        batch_op.create_foreign_key(
            "fk_file_metadata_maintenance_request",
            "maintenance_requests",
            ["organization_id", "resource_id"],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )

    op.create_index(
        "ix_file_metadata_org_resource_created",
        "file_metadata",
        ["organization_id", "resource_type", "resource_id", "created_at"],
    )
    op.create_index(
        "uq_file_metadata_resource_checksum",
        "file_metadata",
        [
            "organization_id",
            "resource_type",
            "resource_id",
            "checksum_sha256",
        ],
        unique=True,
    )

    with op.batch_alter_table("qr_references") as batch_op:
        batch_op.add_column(
            sa.Column("image_storage_key", sa.String(length=255), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_qr_references_image_storage_key", ["image_storage_key"]
        )

    op.create_index(
        "uq_qr_references_active_target",
        "qr_references",
        ["organization_id", "target_type", "target_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_index("uq_qr_references_active_target", table_name="qr_references")
    with op.batch_alter_table("qr_references") as batch_op:
        batch_op.drop_constraint("uq_qr_references_image_storage_key", type_="unique")
        batch_op.drop_column("image_storage_key")

    op.drop_index(
        "ix_file_metadata_org_resource_created",
        table_name="file_metadata",
    )
    op.drop_index(
        "uq_file_metadata_resource_checksum",
        table_name="file_metadata",
    )
    with op.batch_alter_table("file_metadata") as batch_op:
        batch_op.drop_constraint(
            "fk_file_metadata_maintenance_request",
            type_="foreignkey",
        )
        batch_op.drop_constraint("resource_reference_valid", type_="check")
        batch_op.drop_column("checksum_sha256")
        batch_op.drop_column("resource_id")
        batch_op.drop_column("resource_type")
