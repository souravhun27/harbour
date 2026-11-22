"""v2 stage 1: OWNER role, backup owner, billing placeholder, workspace
deletion state and owner-approved HQ support access.

Revision ID: b7e2c4d1a9f3
Revises: f1a2b3c4d5e7
Create Date: 2026-11-21

Data mapping (compatibility layer):
* per organization, the earliest active ORGANIZATION_ADMIN becomes OWNER
  (other organization admins stay ORGANIZATION_ADMIN, shown as "Co-admin");
* organizations with no organization admin promote their earliest active
  MANAGER, who was the workspace creator under the v1 sign-up.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.base import UTCDateTime


revision: str = "b7e2c4d1a9f3"
down_revision: Union[str, None] = "f1a2b3c4d5e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

V1_ROLES = "role IN ('RESIDENT', 'STAFF', 'MANAGER', 'ORGANIZATION_ADMIN')"
V2_ROLES = "role IN ('RESIDENT', 'STAFF', 'MANAGER', 'ORGANIZATION_ADMIN', 'OWNER')"
SUBSCRIPTION = (
    "subscription_status IN ('TRIAL', 'ACTIVE', 'PAST_DUE', 'SUSPENDED', 'CANCELLED')"
)


def _replace_role_check(table: str, short_name: str, expression: str) -> None:
    with op.batch_alter_table(table) as batch_op:
        batch_op.drop_constraint(op.f(f"ck_{table}_{short_name}"), type_="check")
        batch_op.create_check_constraint(short_name, expression)


def _promote_owners() -> None:
    bind = op.get_bind()
    org_ids = [row[0] for row in bind.execute(sa.text("SELECT id FROM organizations"))]
    for org_id in org_ids:
        for role in ("ORGANIZATION_ADMIN", "MANAGER"):
            candidate = bind.execute(
                sa.text(
                    "SELECT id FROM organization_memberships "
                    "WHERE organization_id = :org AND role = :role AND status = 'ACTIVE' "
                    "ORDER BY created_at, id LIMIT 1"
                ),
                {"org": org_id, "role": role},
            ).scalar()
            if candidate is not None:
                bind.execute(
                    sa.text("UPDATE organization_memberships SET role = 'OWNER' WHERE id = :id"),
                    {"id": candidate},
                )
                break


def upgrade() -> None:
    _replace_role_check("organization_memberships", "membership_role", V2_ROLES)
    _replace_role_check("organization_invitations", "invitation_role", V2_ROLES)

    with op.batch_alter_table("organization_memberships") as batch_op:
        batch_op.add_column(
            sa.Column("is_backup_owner", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    with op.batch_alter_table("organizations") as batch_op:
        batch_op.add_column(
            sa.Column("plan", sa.String(length=40), nullable=False, server_default="TRIAL")
        )
        batch_op.add_column(
            sa.Column(
                "subscription_status", sa.String(length=9), nullable=False, server_default="TRIAL"
            )
        )
        batch_op.add_column(sa.Column("trial_ends_at", UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("billing_contact_email", sa.String(length=320), nullable=True))
        batch_op.add_column(sa.Column("deletion_requested_at", UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("deleted_at", UTCDateTime(), nullable=True))
        batch_op.create_check_constraint("subscription_status", SUBSCRIPTION)

    op.create_table(
        "support_access_grants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("granted_by_user_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.func.current_timestamp(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("revoked_at", UTCDateTime(), nullable=True),
        sa.Column("revoked_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_support_access_grants_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"], name=op.f("fk_support_access_grants_granted_by_user_id_users"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"], name=op.f("fk_support_access_grants_revoked_by_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_access_grants")),
    )
    op.create_index("ix_support_access_grants_org_expires", "support_access_grants", ["organization_id", "expires_at"])
    op.create_table(
        "support_access_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("grant_id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("hq_user_id", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=300), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.func.current_timestamp(), nullable=False),
        sa.ForeignKeyConstraint(["grant_id"], ["support_access_grants.id"], name=op.f("fk_support_access_events_grant_id_support_access_grants"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_support_access_events_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["hq_user_id"], ["users.id"], name=op.f("fk_support_access_events_hq_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_support_access_events")),
    )
    op.create_index("ix_support_access_events_org_created", "support_access_events", ["organization_id", "created_at"])

    _promote_owners()

    op.create_index(
        "uq_memberships_one_owner",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        sqlite_where=sa.text("role = 'OWNER'"),
        postgresql_where=sa.text("role = 'OWNER'"),
    )
    op.create_index(
        "uq_memberships_one_backup_owner",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        sqlite_where=sa.text("is_backup_owner"),
        postgresql_where=sa.text("is_backup_owner"),
    )


def downgrade() -> None:
    op.drop_index("uq_memberships_one_backup_owner", table_name="organization_memberships")
    op.drop_index("uq_memberships_one_owner", table_name="organization_memberships")
    op.execute("UPDATE organization_memberships SET role = 'ORGANIZATION_ADMIN' WHERE role = 'OWNER'")
    op.execute(
        "UPDATE organization_invitations SET role = 'ORGANIZATION_ADMIN' WHERE role = 'OWNER'"
    )
    op.drop_index("ix_support_access_events_org_created", table_name="support_access_events")
    op.drop_table("support_access_events")
    op.drop_index("ix_support_access_grants_org_expires", table_name="support_access_grants")
    op.drop_table("support_access_grants")
    with op.batch_alter_table("organizations") as batch_op:
        batch_op.drop_constraint(op.f("ck_organizations_subscription_status"), type_="check")
        batch_op.drop_column("deleted_at")
        batch_op.drop_column("deletion_requested_at")
        batch_op.drop_column("billing_contact_email")
        batch_op.drop_column("trial_ends_at")
        batch_op.drop_column("subscription_status")
        batch_op.drop_column("plan")
    with op.batch_alter_table("organization_memberships") as batch_op:
        batch_op.drop_column("is_backup_owner")
    _replace_role_check("organization_invitations", "invitation_role", V1_ROLES)
    _replace_role_check("organization_memberships", "membership_role", V1_ROLES)
