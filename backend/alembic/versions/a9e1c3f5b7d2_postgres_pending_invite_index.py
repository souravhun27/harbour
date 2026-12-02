"""Make the pending-invitation unique index partial on PostgreSQL too.

The index was created with only ``sqlite_where``, so on PostgreSQL it became a
plain unique index on (organization_id, email): after one invitation to an
address, every later invitation to it (resend, re-invite) failed. SQLite was
already correct, so this is a no-op there.

Revision ID: a9e1c3f5b7d2
Revises: f2b7c9d4e1a3
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a9e1c3f5b7d2"
down_revision: Union[str, None] = "f2b7c9d4e1a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = "uq_invitations_pending_org_email"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(sa.text(f"DROP INDEX IF EXISTS {INDEX}"))
    op.create_index(
        INDEX,
        "organization_invitations",
        ["organization_id", "email"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    # Keep the corrected index: restoring the broken one would block re-invites.
    pass
