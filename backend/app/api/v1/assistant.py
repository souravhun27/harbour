"""Harbour Assistant API: in-app help that knows the asker's own workspace."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.rate_limit import rate_limiter
from app.db.models import User
from app.db.session import get_db
from app.services import assistant as service


router = APIRouter()


class AssistantTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AssistantQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[AssistantTurn] = Field(default_factory=list, max_length=12)
    # The page the person is looking at, so help can be about "here".
    page: str | None = Field(default=None, max_length=300)


class AssistantSuggestion(BaseModel):
    title: str
    link: str


class AssistantReply(BaseModel):
    answer: str
    mode: Literal["ai", "guide"]
    suggestions: list[AssistantSuggestion]
    steps: list[str] = []
    title: str | None = None
    link: str | None = None
    note: str | None = None


class PageIntro(BaseModel):
    title: str
    tip: str


class AssistantInfo(BaseModel):
    ai_enabled: bool
    provider: str | None = None
    starters: list[str]
    page: PageIntro | None = None


def _not_member() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")


@router.get("/{organization_id}/assistant", response_model=AssistantInfo)
def assistant_info(
    organization_id: int,
    page: str | None = Query(default=None, max_length=300),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AssistantInfo:
    try:
        context = service.build_context(database, organization_id, current_user)
    except service.AssistantNotMember:
        raise _not_member() from None
    provider = service.active_provider()
    return AssistantInfo(
        ai_enabled=provider is not None,
        provider=provider.label if provider else None,
        starters=service.starter_questions(context.role, page),
        page=service.page_intro(context.role, page),
    )


@router.post(
    "/{organization_id}/assistant",
    response_model=AssistantReply,
    dependencies=[Depends(rate_limiter(max_requests=20, window_seconds=300, scope="assistant", always=True))],
)
def ask_assistant(
    organization_id: int,
    payload: AssistantQuestion,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> AssistantReply:
    try:
        reply = service.answer_question(
            database,
            organization_id,
            current_user,
            payload.question.strip(),
            [turn.model_dump() for turn in payload.history],
            payload.page,
        )
    except service.AssistantNotMember:
        raise _not_member() from None
    return AssistantReply(
        answer=reply.answer,
        mode=reply.mode,  # type: ignore[arg-type]
        suggestions=[AssistantSuggestion(**s) for s in reply.suggestions],
        steps=reply.steps,
        title=reply.title,
        link=reply.link,
        note=reply.note,
    )
