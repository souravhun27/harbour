"""v2 stage 4: teams, team members, routing rules and the request's team.

No backfill: existing requests have no team (they sit in the manager queue,
exactly as today) and no organization has teams until an admin creates them.

Revision ID: e8a4b6c2d9f1
Revises: d5f2a8c1e6b4
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "e8a4b6c2d9f1"
down_revision: Union[str, None] = "d5f2a8c1e6b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps():
    return [
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("auto_assign", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_teams_organization_id_organizations"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_teams")),
        sa.UniqueConstraint("organization_id", "name", name="uq_teams_organization_name"),
        sa.UniqueConstraint("organization_id", "id", name="uq_teams_organization_id"),
    )
    op.create_table(
        "team_members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("membership_id", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_team_members_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_team_members_team_id_teams"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["membership_id"], ["organization_memberships.id"], name=op.f("fk_team_members_membership_id_organization_memberships"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_team_members")),
        sa.UniqueConstraint("team_id", "membership_id", name="uq_team_members_team_membership"),
    )
    op.create_index("ix_team_members_membership", "team_members", ["membership_id"])
    op.create_table(
        "routing_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=True),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Integer(), server_default="100", nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name=op.f("fk_routing_rules_organization_id_organizations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], name=op.f("fk_routing_rules_building_id_buildings"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_routing_rules_team_id_teams"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_routing_rules")),
    )
    op.create_index("ix_routing_rules_org_category", "routing_rules", ["organization_id", "category"])
    with op.batch_alter_table("maintenance_requests") as batch:
        batch.add_column(sa.Column("team_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_maintenance_requests_team_id_teams"), "teams", ["team_id"], ["id"], ondelete="SET NULL"
        )
    # Auto-assigned jobs have no human "assigned by".
    with op.batch_alter_table("maintenance_assignments") as batch:
        batch.alter_column("assigned_by_user_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    connection = op.get_bind()
    # Auto-assignments get attributed to the person who was assigned.
    connection.execute(sa.text(
        "UPDATE maintenance_assignments SET assigned_by_user_id = ("
        " SELECT m.user_id FROM organization_memberships m"
        " WHERE m.id = maintenance_assignments.assigned_staff_membership_id)"
        " WHERE assigned_by_user_id IS NULL"
    ))
    with op.batch_alter_table("maintenance_assignments") as batch:
        batch.alter_column("assigned_by_user_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("maintenance_requests") as batch:
        batch.drop_constraint(op.f("fk_maintenance_requests_team_id_teams"), type_="foreignkey")
        batch.drop_column("team_id")
    op.drop_index("ix_routing_rules_org_category", table_name="routing_rules")
    op.drop_table("routing_rules")
    op.drop_index("ix_team_members_membership", table_name="team_members")
    op.drop_table("team_members")
    op.drop_table("teams")
