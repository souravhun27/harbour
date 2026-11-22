"""Joining endpoints (Harbour v2): join codes, join requests, residents' flats,
public workspace pages and QR ticket tracking.

Organization endpoints declare their action; ``authorize()`` decides.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.authz import AccessContext, Action, require_action
from app.core.dependencies import get_current_user
from app.core.rate_limit import rate_limiter
from app.db.enums import JoinRequestStatus
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import _EMAIL_PATTERN
from app.services import joining as service

organization_router = APIRouter()
me_router = APIRouter(prefix="/api/v1/me", tags=["joining"])
public_router = APIRouter(prefix="/api/v1/public", tags=["public pages"])


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CodeCreate(_Strict):
    building_id: int | None = Field(default=None, ge=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class CodePatch(_Strict):
    is_active: bool


class Decision(_Strict):
    room_id: int | None = Field(default=None, ge=1)


class HomeChange(_Strict):
    room_id: int | None = Field(default=None, ge=1)


class NewUserJoin(_Strict):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    room_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=300)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(cleaned):
            raise ValueError("Enter a valid email address")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field must not be blank")
        return value.strip()


class ExistingUserJoin(_Strict):
    code: str = Field(min_length=4, max_length=20)
    room_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=300)


_CODE_NOT_FOUND = "This join code isn't valid any more. Ask your manager for a new one."


def _run(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except service.JoinInvalid as error:
        raise HTTPException(error.status_code, error.message) from None
    except service.JoinNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None


# ----------------------------------------------------------- organization side
@organization_router.get("/{organization_id}/join-codes")
def list_join_codes(organization_id: int, context: AccessContext = Depends(require_action(Action.MANAGE_JOIN_CODES)), database: Session = Depends(get_db)):
    return {"items": service.list_codes(database, context)}


@organization_router.post("/{organization_id}/join-codes", status_code=status.HTTP_201_CREATED)
def create_join_code(organization_id: int, body: CodeCreate, context: AccessContext = Depends(require_action(Action.MANAGE_JOIN_CODES)), database: Session = Depends(get_db)):
    return _run(service.create_code, database, context, body.building_id, body.expires_in_days)


@organization_router.patch("/{organization_id}/join-codes/{code_id}")
def change_join_code(organization_id: int, code_id: int, body: CodePatch, context: AccessContext = Depends(require_action(Action.MANAGE_JOIN_CODES)), database: Session = Depends(get_db)):
    return _run(service.set_code_active, database, context, code_id, body.is_active)


@organization_router.get("/{organization_id}/join-requests")
def list_join_requests(
    organization_id: int,
    status_filter: JoinRequestStatus | None = Query(default=JoinRequestStatus.PENDING, alias="status"),
    context: AccessContext = Depends(require_action(Action.REVIEW_JOIN_REQUESTS)),
    database: Session = Depends(get_db),
):
    return {"items": service.list_requests(database, context, status_filter)}


@organization_router.post("/{organization_id}/join-requests/{request_id}/approve")
def approve_join_request(organization_id: int, request_id: int, body: Decision | None = None, context: AccessContext = Depends(require_action(Action.REVIEW_JOIN_REQUESTS)), database: Session = Depends(get_db)):
    return _run(service.decide_request, database, context, request_id, approve=True, room_id=body.room_id if body else None)


@organization_router.post("/{organization_id}/join-requests/{request_id}/decline")
def decline_join_request(organization_id: int, request_id: int, context: AccessContext = Depends(require_action(Action.REVIEW_JOIN_REQUESTS)), database: Session = Depends(get_db)):
    return _run(service.decide_request, database, context, request_id, approve=False)


@organization_router.get("/{organization_id}/flat-options")
def flat_options(organization_id: int, context: AccessContext = Depends(require_action(Action.SET_HOME_ROOM)), database: Session = Depends(get_db)):
    return {"items": service.flat_options(database, context)}


@organization_router.put("/{organization_id}/members/{membership_id}/home")
def set_home(organization_id: int, membership_id: int, body: HomeChange, context: AccessContext = Depends(require_action(Action.SET_HOME_ROOM)), database: Session = Depends(get_db)):
    return _run(service.set_home_room, database, context, membership_id, body.room_id)


# ------------------------------------------------------------------ me
@me_router.get("/join-requests")
def my_join_requests(current_user: User = Depends(get_current_user), database: Session = Depends(get_db)):
    return {"items": service.my_requests(database, current_user)}


@me_router.post(
    "/join-requests",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=900, scope="join_existing", always=True))],
)
def join_with_code(body: ExistingUserJoin, current_user: User = Depends(get_current_user), database: Session = Depends(get_db)):
    try:
        return service.request_as_existing_user(database, body.code, current_user, room_id=body.room_id, note=body.note)
    except service.JoinNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _CODE_NOT_FOUND) from None
    except service.JoinInvalid as error:
        raise HTTPException(error.status_code, error.message) from None


@me_router.post("/join-requests/{request_id}/cancel")
def cancel_join_request(request_id: int, current_user: User = Depends(get_current_user), database: Session = Depends(get_db)):
    return _run(service.cancel_my_request, database, current_user, request_id)


# ---------------------------------------------------------------- public
@public_router.get(
    "/join/{code}",
    dependencies=[Depends(rate_limiter(max_requests=30, window_seconds=300, scope="join_preview", always=True))],
)
def preview_join_code(code: str, database: Session = Depends(get_db)):
    try:
        return service.preview_code(database, code)
    except service.JoinNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _CODE_NOT_FOUND) from None


@public_router.post(
    "/join/{code}",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limiter(max_requests=5, window_seconds=900, scope="join_new", always=True))],
)
def join_as_new_user(code: str, body: NewUserJoin, database: Session = Depends(get_db)):
    from app.services.platform_admin import setting_value

    try:
        if not setting_value(database, "registration_enabled"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "New accounts are switched off right now.")
        return service.request_as_new_user(
            database, code, full_name=body.full_name, email=body.email, password=body.password,
            room_id=body.room_id, note=body.note,
        )
    except service.JoinNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _CODE_NOT_FOUND) from None
    except service.JoinInvalid as error:
        raise HTTPException(error.status_code, error.message) from None


@public_router.get(
    "/workspaces/{slug}",
    dependencies=[Depends(rate_limiter(max_requests=60, window_seconds=300, scope="workspace_page", always=True))],
)
def workspace_page(slug: str, database: Session = Depends(get_db)):
    """What a branded workspace sign-in page shows: name and type only."""
    from app.db.models import Organization

    organization = database.scalar(select(Organization).where(Organization.slug == slug.strip().lower()[:80]))
    if organization is None or not organization.is_active or organization.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "We couldn't find that workspace. Check the link with your manager.")
    return {
        "name": organization.name,
        "slug": organization.slug,
        "organization_type": organization.organization_type.value,
    }


@public_router.get(
    "/track/{ticket}",
    dependencies=[Depends(rate_limiter(max_requests=30, window_seconds=300, scope="ticket_track", always=True))],
)
def track_ticket(ticket: str, database: Session = Depends(get_db)):
    """Status of a QR report, for the person holding its secret ticket number."""
    from app.services.public_reports import track

    result = track(database, ticket)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "We couldn't find a report with that ticket number.")
    return result
