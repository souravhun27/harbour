"""Allow public (no-account) maintenance reports submitted through room QR codes

Revision ID: f1a2b3c4d5e7
Revises: e3c4d5e6f7a8
Create Date: 2026-11-21

Public reports have no creating account, so the creator, the initial status
history actor and the photo uploader become nullable. Reports record where they
came from (``source``) and the reporter's name/contact.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f1a2b3c4d5e7"
down_revision: Union[str, None] = "e3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REPORTER_VALID = (
    "(source = 'MEMBER' AND created_by IS NOT NULL) OR "
    "(source = 'PUBLIC_QR' AND created_by IS NULL AND reporter_name IS NOT NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table("maintenance_requests") as batch_op:
        batch_op.add_column(
            sa.Column("source", sa.String(length=9), nullable=False, server_default="MEMBER")
        )
        batch_op.add_column(sa.Column("reporter_name", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("reporter_contact", sa.String(length=320), nullable=True))
        batch_op.alter_column("created_by", existing_type=sa.Integer(), nullable=True)
        batch_op.create_check_constraint(
            "maintenance_request_source", "source IN ('MEMBER', 'PUBLIC_QR')"
        )
        batch_op.create_check_constraint("reporter_valid", REPORTER_VALID)
    with op.batch_alter_table("maintenance_request_status_history") as batch_op:
        batch_op.alter_column("actor_user_id", existing_type=sa.Integer(), nullable=True)
    with op.batch_alter_table("file_metadata") as batch_op:
        batch_op.alter_column("uploaded_by_user_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    bind = op.get_bind()
    public = bind.execute(
        sa.text("SELECT COUNT(*) FROM maintenance_requests WHERE source = 'PUBLIC_QR'")
    ).scalar()
    if public:
        raise RuntimeError(
            f"Cannot downgrade: {public} public QR report(s) have no member creator. "
            "Remove or reassign them first."
        )
    with op.batch_alter_table("file_metadata") as batch_op:
        batch_op.alter_column("uploaded_by_user_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("maintenance_request_status_history") as batch_op:
        batch_op.alter_column("actor_user_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("maintenance_requests") as batch_op:
        batch_op.drop_constraint(op.f("ck_maintenance_requests_reporter_valid"), type_="check")
        batch_op.drop_constraint(
            op.f("ck_maintenance_requests_maintenance_request_source"), type_="check"
        )
        batch_op.alter_column("created_by", existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column("reporter_contact")
        batch_op.drop_column("reporter_name")
        batch_op.drop_column("source")
