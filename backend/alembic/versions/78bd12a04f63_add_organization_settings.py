"""add organization settings

Revision ID: 78bd12a04f63
Revises: 4a91c6ef0d32
Create Date: 2026-10-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "78bd12a04f63"
down_revision: Union[str, None] = "4a91c6ef0d32"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "settings",
            sa.JSON(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("organizations", "settings")
