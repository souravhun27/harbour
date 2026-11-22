"""add platform administrator flag

Revision ID: 4a91c6ef0d32
Revises: 6cc3d0e2228d
Create Date: 2026-10-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4a91c6ef0d32"
down_revision: Union[str, None] = "6cc3d0e2228d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("uq_users_email_normalized", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "is_platform_admin",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
    op.create_index(
        "uq_users_email_normalized",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_users_email_normalized", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("is_platform_admin")
    op.create_index(
        "uq_users_email_normalized",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )
