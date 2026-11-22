"""Teams and routing-rule endpoints (Harbour v2, Stage 4).

Every endpoint declares its action; ``authorize()`` makes the decision.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, require_action
from app.db.session import get_db
from app.services import teams as service
from app.services.teams import TeamInvalid, TeamNotFound

router = APIRouter()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TeamCreate(_Strict):
    name: str = Field(min_length=1, max_length=80)
    auto_assign: bool = False


class TeamPatch(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    auto_assign: bool | None = None
    is_active: bool | None = None


class RuleCreate(_Strict):
    category: str = Field(min_length=1, max_length=80)
    building_id: int | None = None
    priority: int = Field(default=100, ge=0, le=10_000)


class MemberAdd(_Strict):
    membership_id: int


def _run(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except TeamInvalid as error:
        raise HTTPException(error.status_code, error.message) from None
    except TeamNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None


@router.get("/{organization_id}/teams")
def list_teams(organization_id: int, context: AccessContext = Depends(require_action(Action.VIEW_TEAMS)), database: Session = Depends(get_db)):
    return service.list_teams(database, context.organization)


@router.get("/{organization_id}/my-teams")
def my_teams(organization_id: int, context: AccessContext = Depends(require_action(Action.VIEW_ORGANIZATION)), database: Session = Depends(get_db)):
    return {"teams": service.my_teams(database, context.membership)}


@router.post("/{organization_id}/teams", status_code=status.HTTP_201_CREATED)
def create_team(organization_id: int, request: TeamCreate, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(service.create_team, database, context.organization, context.user, request.name, request.auto_assign)


@router.post("/{organization_id}/teams/template")
def add_template_teams(organization_id: int, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(service.add_template_teams, database, context.organization, context.user)


@router.post("/{organization_id}/teams/route-waiting")
def route_waiting(organization_id: int, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(service.route_waiting_requests, database, context.organization, context.user)


@router.patch("/{organization_id}/teams/{team_id}")
def update_team(organization_id: int, team_id: int, request: TeamPatch, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(
        service.update_team, database, context.organization, context.user, team_id,
        name=request.name, auto_assign=request.auto_assign, is_active=request.is_active,
    )


@router.post("/{organization_id}/teams/{team_id}/rules", status_code=status.HTTP_201_CREATED)
def add_rule(organization_id: int, team_id: int, request: RuleCreate, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(service.add_rule, database, context.organization, context.user, team_id, request.category, request.building_id, request.priority)


@router.delete("/{organization_id}/routing-rules/{rule_id}")
def delete_rule(organization_id: int, rule_id: int, context: AccessContext = Depends(require_action(Action.MANAGE_TEAMS)), database: Session = Depends(get_db)):
    return _run(service.delete_rule, database, context.organization, context.user, rule_id)


@router.post("/{organization_id}/teams/{team_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(organization_id: int, team_id: int, request: MemberAdd, context: AccessContext = Depends(require_action(Action.MANAGE_TEAM_MEMBERS)), database: Session = Depends(get_db)):
    return _run(service.add_member, database, context.organization, context.membership, context.user, team_id, request.membership_id)


@router.delete("/{organization_id}/teams/{team_id}/members/{membership_id}")
def remove_member(organization_id: int, team_id: int, membership_id: int, context: AccessContext = Depends(require_action(Action.MANAGE_TEAM_MEMBERS)), database: Session = Depends(get_db)):
    return _run(service.remove_member, database, context.organization, context.membership, context.user, team_id, membership_id)
