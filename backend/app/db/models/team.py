"""Teams and routing rules (Harbour v2, Stage 4).

* A **team** groups staff by the kind of work they do (Plumbing, Electrical…).
* A **routing rule** sends new requests of a category — optionally only in one
  building — to a team. More specific rules (with a building) win; then the
  lower ``priority`` number wins. No matching rule → the manager queue.
* With ``auto_assign`` a routed request goes straight to the least-busy team
  member whose working area covers it; otherwise it waits in the team queue.
"""

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Team(TimestampMixin, Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_teams_organization_name"),
        UniqueConstraint("organization_id", "id", name="uq_teams_organization_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    auto_assign: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())

    members: Mapped[list["TeamMember"]] = relationship(back_populates="team", cascade="all, delete-orphan")


class TeamMember(TimestampMixin, Base):
    __tablename__ = "team_members"
    __table_args__ = (
        UniqueConstraint("team_id", "membership_id", name="uq_team_members_team_membership"),
        Index("ix_team_members_membership", "membership_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("organization_memberships.id", ondelete="CASCADE"), nullable=False
    )

    team: Mapped[Team] = relationship(back_populates="members")


class RoutingRule(TimestampMixin, Base):
    __tablename__ = "routing_rules"
    __table_args__ = (Index("ix_routing_rules_org_category", "organization_id", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(80), nullable=False)  # stored upper-case
    building_id: Mapped[int | None] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default="100")
