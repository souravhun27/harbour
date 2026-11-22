from sqlalchemy import (
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy import event, false, text
from sqlalchemy.orm.attributes import NEVER_SET, NO_VALUE
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.enums import MembershipRole, MembershipStatus


class OrganizationMembership(TimestampMixin, Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "user_id", name="uq_memberships_organization_user"
        ),
        UniqueConstraint(
            "organization_id", "id", name="uq_memberships_organization_id"
        ),
        Index("ix_memberships_user_organization", "user_id", "organization_id"),
        # v2: at most one owner and one backup owner per organization.
        Index(
            "uq_memberships_one_owner",
            "organization_id",
            unique=True,
            sqlite_where=text("role = 'OWNER'"),
            postgresql_where=text("role = 'OWNER'"),
        ),
        Index(
            "uq_memberships_one_backup_owner",
            "organization_id",
            unique=True,
            sqlite_where=text("is_backup_owner"),
            postgresql_where=text("is_backup_owner"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[MembershipRole] = mapped_column(
        SAEnum(
            MembershipRole,
            name="membership_role",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    status: Mapped[MembershipStatus] = mapped_column(
        SAEnum(
            MembershipStatus,
            name="membership_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
        default=MembershipStatus.ACTIVE,
        server_default=MembershipStatus.ACTIVE.value,
    )
    # The required backup owner / billing contact: an active co-admin.
    is_backup_owner: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # v2 Stage 2: position within the organization's template. Must sit on this
    # membership's role; NULL or a mismatch falls back to the role's default.
    position_key: Mapped[str | None] = mapped_column(String(40))
    # v2 joining: a resident's own flat / unit (NULL = not linked yet).
    home_room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))

    organization: Mapped["Organization"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(back_populates="memberships")


@event.listens_for(OrganizationMembership.role, "set")
def _reset_position_on_role_change(target, value, oldvalue, initiator):  # noqa: ARG001
    """v2: a new level means the role's default position until one is chosen."""
    if oldvalue is NO_VALUE or oldvalue is NEVER_SET or oldvalue is None:
        return
    if value != oldvalue:
        target.position_key = None
