"""Keep a database copy of uploaded files.

Free hosts wipe their disk on restart; uploaded photos and QR images are now
also stored in the database and restored from it when the disk copy is gone.

Revision ID: c4d2e6f8a1b3
Revises: a9e1c3f5b7d2
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.base import UTCDateTime


revision: str = "c4d2e6f8a1b3"
down_revision: Union[str, None] = "a9e1c3f5b7d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("storage_key", name="pk_stored_files"),
    )


def downgrade() -> None:
    op.drop_table("stored_files")
