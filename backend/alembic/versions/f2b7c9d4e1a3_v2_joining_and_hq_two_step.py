"""v2 joining and HQ: invite extras, resident flats, join codes, HQ two-step sign-in,
QR ticket tracking.

* organization_invitations: full_name, area (JSON), team_id, room_id
* organization_memberships: home_room_id (a resident's flat)
* users: totp_secret, totp_pending_secret, totp_enabled_at, totp_last_step
* maintenance_requests: public_tracking_code (QR reporter's ticket number)
* new tables join_codes and join_requests

No backfill: existing invitations behave exactly as before (nothing extra to
apply), residents start unlinked to a flat, HQ accounts set up two-step sign-in
the first time they use /hq, and older QR reports simply have no ticket code.

Revision ID: f2b7c9d4e1a3
Revises: e8a4b6c2d9f1
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "f2b7c9d4e1a3"
down_revision: Union[str, None] = "e8a4b6c2d9f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps():
    return [
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    with op.batch_alter_table("organization_invitations") as batch:
        batch.add_column(sa.Column("full_name", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("area", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("team_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("room_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_organization_invitations_team_id_teams"), "teams", ["team_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_foreign_key(
            op.f("fk_organization_invitations_room_id_rooms"), "rooms", ["room_id"], ["id"], ondelete="SET NULL"
        )
    with op.batch_alter_table("organization_memberships") as batch:
        batch.add_column(sa.Column("home_room_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_organization_memberships_home_room_id_rooms"), "rooms", ["home_room_id"], ["id"], ondelete="SET NULL"
        )
    # The expression index on lower(email) can't survive a SQLite table copy,
    # so it is dropped and recreated around the change (as in 4a91c6ef0d32).
    op.drop_index("uq_users_email_normalized", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("totp_secret", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("totp_pending_secret", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("totp_enabled_at", UTCDateTime(), nullable=True))
        batch.add_column(sa.Column("totp_last_step", sa.Integer(), nullable=True))
    op.create_index("uq_users_email_normalized", "users", [sa.text("lower(email)")], unique=True)
    with op.batch_alter_table("maintenance_requests") as batch:
        batch.add_column(sa.Column("public_tracking_code", sa.String(length=16), nullable=True))
        batch.create_unique_constraint(
            op.f("uq_maintenance_requests_public_tracking_code"), ["public_tracking_code"]
        )

    op.create_table(
        "join_codes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=True),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("uses", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_join_codes_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], name=op.f("fk_join_codes_building_id_buildings"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name=op.f("fk_join_codes_created_by_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_join_codes")),
        sa.UniqueConstraint("code", name=op.f("uq_join_codes_code")),
    )
    op.create_index("ix_join_codes_org", "join_codes", ["organization_id"])
    op.create_table(
        "join_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("join_code_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column(
            "status",
            sa.Enum("PENDING", "APPROVED", "REJECTED", "CANCELLED", name="join_request_status", native_enum=False, create_constraint=True, length=20),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("decided_by_user_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", UTCDateTime(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_join_requests_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["join_code_id"], ["join_codes.id"], name=op.f("fk_join_requests_join_code_id_join_codes"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_join_requests_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], name=op.f("fk_join_requests_room_id_rooms"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["decided_by_user_id"], ["users.id"], name=op.f("fk_join_requests_decided_by_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_join_requests")),
    )
    op.create_index("ix_join_requests_org_status", "join_requests", ["organization_id", "status"])
    op.create_index(
        "uq_join_requests_pending_user",
        "join_requests",
        ["organization_id", "user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'PENDING'"),
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_index("uq_join_requests_pending_user", table_name="join_requests")
    op.drop_index("ix_join_requests_org_status", table_name="join_requests")
    op.drop_table("join_requests")
    op.drop_index("ix_join_codes_org", table_name="join_codes")
    op.drop_table("join_codes")
    with op.batch_alter_table("maintenance_requests") as batch:
        batch.drop_constraint(op.f("uq_maintenance_requests_public_tracking_code"), type_="unique")
        batch.drop_column("public_tracking_code")
    op.drop_index("uq_users_email_normalized", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("totp_last_step")
        batch.drop_column("totp_enabled_at")
        batch.drop_column("totp_pending_secret")
        batch.drop_column("totp_secret")
    op.create_index("uq_users_email_normalized", "users", [sa.text("lower(email)")], unique=True)
    with op.batch_alter_table("organization_memberships") as batch:
        batch.drop_constraint(op.f("fk_organization_memberships_home_room_id_rooms"), type_="foreignkey")
        batch.drop_column("home_room_id")
    with op.batch_alter_table("organization_invitations") as batch:
        batch.drop_constraint(op.f("fk_organization_invitations_room_id_rooms"), type_="foreignkey")
        batch.drop_constraint(op.f("fk_organization_invitations_team_id_teams"), type_="foreignkey")
        batch.drop_column("room_id")
        batch.drop_column("team_id")
        batch.drop_column("area")
        batch.drop_column("full_name")
