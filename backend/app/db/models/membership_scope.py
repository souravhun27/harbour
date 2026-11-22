"""Where a manager or staff member works (Harbour v2, Stage 3).

A membership with **no rows** here covers the whole organization (the
compatibility default for all existing data). Rows narrow the area to any mix
of common areas (spaces in no building), whole buildings and single floors.
See :mod:`app.core.scopes` for how scopes are evaluated.
"""

from datetime import datetime

from sqlalchemy import Enum as SAEnum, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime
from app.db.enums import ScopeKind


class MembershipScope(Base):
    __tablename__ = "membership_scopes"
    __table_args__ = (
        Index("ix_membership_scopes_membership", "membership_id"),
        Index("ix_membership_scopes_org", "organization_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("organization_memberships.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[ScopeKind] = mapped_column(
        SAEnum(
            ScopeKind,
            name="scope_kind",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [item.value for item in enum],
            length=20,
        ),
        nullable=False,
    )
    building_id: Mapped[int | None] = mapped_column(
        ForeignKey("buildings.id", ondelete="CASCADE")
    )
    floor_id: Mapped[int | None] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, server_default=func.current_timestamp()
    )
