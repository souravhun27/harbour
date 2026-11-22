from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class OrganizationProfile(TimestampMixin, Base):
    __tablename__ = "organization_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_organization_profiles_organization"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    building_name: Mapped[str | None] = mapped_column(String(160))
    introduction: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(String(500))
    contact_email: Mapped[str | None] = mapped_column(String(320))
    contact_phone: Mapped[str | None] = mapped_column(String(40))
    website_url: Mapped[str | None] = mapped_column(String(500))
    office_hours: Mapped[str | None] = mapped_column(String(1000))
    office_location: Mapped[str | None] = mapped_column(String(500))
    maintenance_contact: Mapped[str | None] = mapped_column(String(500))
    management_contact: Mapped[str | None] = mapped_column(String(500))
    support_contact: Mapped[str | None] = mapped_column(String(500))
    general_notices: Mapped[str | None] = mapped_column(Text)
    accessibility_information: Mapped[str | None] = mapped_column(Text)
    wifi_instructions: Mapped[str | None] = mapped_column(Text)
    parking_information: Mapped[str | None] = mapped_column(Text)
    visitor_policy: Mapped[str | None] = mapped_column(Text)
    quiet_hours: Mapped[str | None] = mapped_column(String(500))
    shared_space_rules: Mapped[str | None] = mapped_column(Text)
    waste_instructions: Mapped[str | None] = mapped_column(Text)
    move_in_information: Mapped[str | None] = mapped_column(Text)
    maintenance_instructions: Mapped[str | None] = mapped_column(Text)
    emergency_procedures: Mapped[str | None] = mapped_column(Text)
    is_published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="information_profile"
    )


class OrganizationContact(TimestampMixin, Base):
    __tablename__ = "organization_contacts"
    __table_args__ = (
        CheckConstraint("display_order >= 0", name="display_order_nonnegative"),
        CheckConstraint(
            "category IN ('MANAGEMENT', 'RECEPTION', 'MAINTENANCE', 'SECURITY', "
            "'FACILITIES', 'HOSPITALITY', 'EMERGENCY', 'MEDICAL', 'HOUSEKEEPING', 'OTHER')",
            name="category_valid",
        ),
        CheckConstraint(
            "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')",
            name="audience_valid",
        ),
        Index(
            "ix_organization_contacts_org_display_order",
            "organization_id",
            "display_order",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(320))
    availability: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(String(1000))
    location: Mapped[str | None] = mapped_column(String(500))
    audience: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ALL", server_default="ALL"
    )
    is_emergency: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="information_contacts"
    )


class OrganizationInformationSection(TimestampMixin, Base):
    __tablename__ = "organization_information_sections"
    __table_args__ = (
        CheckConstraint("display_order >= 0", name="display_order_nonnegative"),
        CheckConstraint(
            "section_type IN ('FACILITY', 'POLICY', 'RESIDENT_INFO', 'FAQ')",
            name="section_type_valid",
        ),
        CheckConstraint(
            "audience IN ('ALL', 'RESIDENTS', 'STAFF', 'MANAGERS')",
            name="audience_valid",
        ),
        Index(
            "ix_organization_information_sections_org_order",
            "organization_id",
            "display_order",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    section_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    audience: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ALL", server_default="ALL"
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="information_sections"
    )


class OrganizationDashboardPreference(TimestampMixin, Base):
    __tablename__ = "organization_dashboard_preferences"

    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    manager_widgets: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=lambda: ["maintenance", "bookings", "spaces", "information"]
    )
    resident_sections: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: ["overview", "contacts", "facilities", "policies", "resident_info", "faqs"],
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="dashboard_preferences"
    )
