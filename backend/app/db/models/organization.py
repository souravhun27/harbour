import re

from datetime import datetime

from sqlalchemy import Boolean, Enum as SAEnum, JSON, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, TimestampMixin, UTCDateTime
from app.db.enums import OrganizationType, SubscriptionStatus


def _trial_end() -> datetime:
    from datetime import UTC, timedelta

    from app.core.plans import TRIAL_DAYS

    return datetime.now(UTC) + timedelta(days=TRIAL_DAYS)


class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_organizations_slug"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    organization_type: Mapped[OrganizationType] = mapped_column(
        SAEnum(
            OrganizationType,
            name="organization_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1"
    )
    settings: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    # v2 billing placeholder (no payments yet) and owner-controlled lifecycle.
    plan: Mapped[str] = mapped_column(
        String(40), nullable=False, default="TRIAL", server_default="TRIAL"
    )
    subscription_status: Mapped[SubscriptionStatus] = mapped_column(
        SAEnum(
            SubscriptionStatus,
            name="subscription_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=SubscriptionStatus.TRIAL,
        server_default=SubscriptionStatus.TRIAL.value,
    )
    # New workspaces start a free trial (app.core.plans.TRIAL_DAYS).
    trial_ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), default=_trial_end)
    billing_contact_email: Mapped[str | None] = mapped_column(String(320))
    deletion_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # v2 Stage 2: fixed template of default positions (see app.core.positions).
    # NULL means "derive from organization_type" (compatibility).
    template_key: Mapped[str | None] = mapped_column(String(30))

    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    assets: Mapped[list["Asset"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    maintenance_requests: Mapped[list["MaintenanceRequest"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    maintenance_assignments: Mapped[list["MaintenanceAssignment"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    work_notes: Mapped[list["WorkNote"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    bookings: Mapped[list["RoomBooking"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    booking_history: Mapped[list["RoomBookingStatusHistory"]] = relationship(
        passive_deletes="all", overlaps="booking,history"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    announcements: Mapped[list["Announcement"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    files: Mapped[list["FileMetadata"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    qr_references: Mapped[list["QRReference"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    information_profile: Mapped["OrganizationProfile | None"] = relationship(
        back_populates="organization", uselist=False, passive_deletes="all"
    )
    information_contacts: Mapped[list["OrganizationContact"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    information_sections: Mapped[list["OrganizationInformationSection"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    dashboard_preferences: Mapped["OrganizationDashboardPreference | None"] = relationship(
        back_populates="organization", uselist=False, passive_deletes="all"
    )
    # Building hierarchy
    buildings: Mapped[list["Building"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    blocks: Mapped[list["Block"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )
    floors: Mapped[list["Floor"]] = relationship(
        back_populates="organization", passive_deletes="all"
    )

    @validates("slug")
    def validate_slug(self, _key: str, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", normalized):
            raise ValueError("Slug must contain lowercase letters, numbers, and hyphens")
        return normalized
