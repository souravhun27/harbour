"""add organization information and dashboard preferences

Revision ID: c582bd71f4a9
Revises: 9f12a0c6d4b7
Create Date: 2026-10-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.base import UTCDateTime


revision: str = "c582bd71f4a9"
down_revision: Union[str, None] = "9f12a0c6d4b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("room_bookings") as batch_op:
        batch_op.create_unique_constraint(
            "uq_room_bookings_organization_id", ["organization_id", "id"]
        )
        batch_op.add_column(sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("decision_reason", sa.Text(), nullable=True))
        batch_op.create_foreign_key(
            "fk_room_bookings_reviewed_by_user_id_users",
            "users",
            ["reviewed_by_user_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_room_bookings_reviewer_membership",
            "organization_memberships",
            ["organization_id", "reviewed_by_user_id"],
            ["organization_id", "user_id"],
            ondelete="RESTRICT",
        )

    op.create_table(
        "room_booking_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column(
            "previous_status",
            sa.Enum(
                "PENDING",
                "CONFIRMED",
                "REJECTED",
                "CANCELLED",
                "COMPLETED",
                name="room_booking_history_previous_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=True,
        ),
        sa.Column(
            "new_status",
            sa.Enum(
                "PENDING",
                "CONFIRMED",
                "REJECTED",
                "CANCELLED",
                "COMPLETED",
                name="room_booking_history_new_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            UTCDateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_room_booking_status_history_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "booking_id"],
            ["room_bookings.organization_id", "room_bookings.id"],
            name="fk_room_booking_history_booking_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_room_booking_history_actor_membership",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_room_booking_status_history_actor_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_room_booking_status_history"),
    )
    op.create_index(
        "ix_room_booking_status_history_booking_created",
        "room_booking_status_history",
        ["organization_id", "booking_id", "created_at"],
    )
    op.execute(
        sa.text(
            "INSERT INTO room_booking_status_history "
            "(organization_id, booking_id, previous_status, new_status, actor_user_id, note, created_at) "
            "SELECT organization_id, id, NULL, status, booked_by_user_id, "
            "'Booking status snapshot recorded by migration', created_at FROM room_bookings"
        )
    )

    op.create_table(
        "organization_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("building_name", sa.String(length=160), nullable=True),
        sa.Column("introduction", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("contact_email", sa.String(length=320), nullable=True),
        sa.Column("contact_phone", sa.String(length=40), nullable=True),
        sa.Column("website_url", sa.String(length=500), nullable=True),
        sa.Column("office_hours", sa.String(length=1000), nullable=True),
        sa.Column("office_location", sa.String(length=500), nullable=True),
        sa.Column("maintenance_contact", sa.String(length=500), nullable=True),
        sa.Column("management_contact", sa.String(length=500), nullable=True),
        sa.Column("support_contact", sa.String(length=500), nullable=True),
        sa.Column("general_notices", sa.Text(), nullable=True),
        sa.Column("accessibility_information", sa.Text(), nullable=True),
        sa.Column("wifi_instructions", sa.Text(), nullable=True),
        sa.Column("parking_information", sa.Text(), nullable=True),
        sa.Column("visitor_policy", sa.Text(), nullable=True),
        sa.Column("quiet_hours", sa.String(length=500), nullable=True),
        sa.Column("shared_space_rules", sa.Text(), nullable=True),
        sa.Column("waste_instructions", sa.Text(), nullable=True),
        sa.Column("move_in_information", sa.Text(), nullable=True),
        sa.Column("maintenance_instructions", sa.Text(), nullable=True),
        sa.Column("emergency_procedures", sa.Text(), nullable=True),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_organization_profiles_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_profiles"),
        sa.UniqueConstraint("organization_id", name="uq_organization_profiles_organization"),
    )
    op.create_table(
        "organization_contacts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("availability", sa.String(length=500), nullable=True),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("is_emergency", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("display_order >= 0", name="ck_organization_contacts_display_order_nonnegative"),
        sa.CheckConstraint(
            "category IN ('MANAGEMENT', 'RECEPTION', 'MAINTENANCE', 'SECURITY', "
            "'FACILITIES', 'HOSPITALITY', 'OTHER')",
            name="ck_organization_contacts_category_valid",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_organization_contacts_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_contacts"),
    )
    op.create_index(
        "ix_organization_contacts_org_display_order",
        "organization_contacts",
        ["organization_id", "display_order", "id"],
    )
    op.create_table(
        "organization_information_sections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("section_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_published", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("display_order >= 0", name="ck_organization_information_sections_display_order_nonnegative"),
        sa.CheckConstraint(
            "section_type IN ('FACILITY', 'POLICY', 'RESIDENT_INFO', 'FAQ')",
            name="ck_organization_information_sections_type_valid",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_organization_information_sections_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_information_sections"),
    )
    op.create_index(
        "ix_organization_information_sections_org_order",
        "organization_information_sections",
        ["organization_id", "display_order", "id"],
    )
    op.create_table(
        "organization_dashboard_preferences",
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column(
            "manager_widgets",
            sa.JSON(),
            server_default=sa.text("'[\"maintenance\", \"bookings\", \"spaces\", \"information\"]'"),
            nullable=False,
        ),
        sa.Column(
            "resident_sections",
            sa.JSON(),
            server_default=sa.text("'[\"overview\", \"contacts\", \"facilities\", \"policies\", \"resident_info\", \"faqs\"]'"),
            nullable=False,
        ),
        sa.Column("created_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", UTCDateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_organization_dashboard_preferences_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("organization_id", name="pk_organization_dashboard_preferences"),
    )


def downgrade() -> None:
    op.drop_table("organization_dashboard_preferences")
    op.drop_index(
        "ix_organization_information_sections_org_order",
        table_name="organization_information_sections",
    )
    op.drop_table("organization_information_sections")
    op.drop_index(
        "ix_organization_contacts_org_display_order",
        table_name="organization_contacts",
    )
    op.drop_table("organization_contacts")
    op.drop_table("organization_profiles")
    op.drop_index(
        "ix_room_booking_status_history_booking_created",
        table_name="room_booking_status_history",
    )
    op.drop_table("room_booking_status_history")
    with op.batch_alter_table("room_bookings") as batch_op:
        batch_op.drop_constraint(
            "fk_room_bookings_reviewer_membership", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_room_bookings_reviewed_by_user_id_users", type_="foreignkey"
        )
        batch_op.drop_column("decision_reason")
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by_user_id")
        batch_op.drop_constraint("uq_room_bookings_organization_id", type_="unique")
