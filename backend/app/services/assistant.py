"""Harbour Assistant: answers "how do I…?" and "what's happening with…?" questions.

Two modes, so it works on a free deployment with no paid services:

* Built-in (always available): matches the question against a help guide of
  Harbour's real workflows and adds facts from the asker's own data.
* AI (when a key is set): the same guide and facts go to a language model that
  answers free-form questions in the asker's language. Free providers come
  first: Google Gemini (GEMINI_API_KEY) and Groq (GROQ_API_KEY), both with a
  free API tier. Claude (ANTHROPIC_API_KEY) is an optional paid choice.

Privacy: the facts come only from data the asker can already see: their own
reports, jobs assigned to them, and (for owners and co-admins, who see the
whole workspace) pending invitation and join-request counts. Nothing else from
the workspace is sent to the model.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.enums import (
    InvitationStatus,
    JoinRequestStatus,
    MembershipRole,
    MembershipStatus,
    RequestStatus,
)
from app.db.models import (
    MaintenanceAssignment,
    MaintenanceRequest,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from app.db.models.join import JoinRequest
from app.services.assistant_guide import (
    DEFAULT_STARTERS,
    GUIDES,
    Guide,
    guide_text_for_prompt,
    match,
    page_help,
    role_group,
)


logger = logging.getLogger("harbour.assistant")

ROLE_NAMES = {
    MembershipRole.OWNER: "Owner",
    MembershipRole.ORGANIZATION_ADMIN: "Co-admin",
    MembershipRole.MANAGER: "Manager",
    MembershipRole.STAFF: "Staff",
    MembershipRole.RESIDENT: "Resident",
}
ADMIN_ROLES = {MembershipRole.OWNER, MembershipRole.ORGANIZATION_ADMIN}
MANAGING_ROLES = ADMIN_ROLES | {MembershipRole.MANAGER}
ACTIVE_STATUSES = (
    RequestStatus.OPEN,
    RequestStatus.ASSIGNED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.ON_HOLD,
)


@dataclass
class AssistantContext:
    organization_name: str
    role: MembershipRole
    user_name: str
    facts: list[str] = field(default_factory=list)


@dataclass
class AssistantAnswer:
    answer: str  # short intro or the whole reply
    mode: str  # "ai" or "guide"
    suggestions: list[dict[str, str]]  # related pages: {"title", "link"}
    steps: list[str] = field(default_factory=list)  # numbered steps; **x** marks a UI label
    title: str | None = None  # what the steps are for
    link: str | None = None  # "Take me there" page
    note: str | None = None  # a tip shown after the steps


class AssistantNotMember(Exception):
    pass


def _membership(database: Session, organization_id: int, user: User) -> OrganizationMembership:
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    if membership is None:
        raise AssistantNotMember
    return membership


def build_context(database: Session, organization_id: int, user: User) -> AssistantContext:
    """Facts the asker can already see in the app, and nothing more."""
    membership = _membership(database, organization_id, user)
    organization = database.get(Organization, organization_id)
    context = AssistantContext(
        organization_name=organization.name if organization else "your workspace",
        role=membership.role,
        user_name=user.full_name,
    )

    mine = database.scalars(
        select(MaintenanceRequest)
        .where(
            MaintenanceRequest.organization_id == organization_id,
            MaintenanceRequest.created_by == user.id,
        )
        .order_by(MaintenanceRequest.created_at.desc())
        .limit(5)
    ).all()
    if mine:
        lines = "; ".join(f"\"{r.title}\" is {r.status.value.replace('_', ' ').lower()}" for r in mine)
        context.facts.append(f"Your latest reports: {lines}.")
    else:
        context.facts.append("You haven't reported any problems yet.")

    if membership.role == MembershipRole.STAFF:
        jobs = database.scalars(
            select(MaintenanceRequest)
            .join(MaintenanceAssignment, MaintenanceAssignment.maintenance_request_id == MaintenanceRequest.id)
            .where(
                MaintenanceAssignment.organization_id == organization_id,
                MaintenanceAssignment.assigned_staff_membership_id == membership.id,
                MaintenanceAssignment.ended_at.is_(None),
                MaintenanceRequest.status.in_(ACTIVE_STATUSES),
            )
            .order_by(MaintenanceRequest.created_at)
            .limit(5)
        ).all()
        if jobs:
            lines = "; ".join(f"\"{r.title}\" ({r.status.value.replace('_', ' ').lower()})" for r in jobs)
            context.facts.append(f"Jobs assigned to you: {lines}.")
        else:
            context.facts.append("No open jobs are assigned to you right now.")

    if membership.role in ADMIN_ROLES:
        from datetime import UTC, datetime

        pending_invites = database.scalar(
            select(func.count(OrganizationInvitation.id)).where(
                OrganizationInvitation.organization_id == organization_id,
                OrganizationInvitation.status == InvitationStatus.PENDING,
                OrganizationInvitation.expires_at > datetime.now(UTC),
            )
        ) or 0
        waiting = database.scalar(
            select(func.count(JoinRequest.id)).where(
                JoinRequest.organization_id == organization_id,
                JoinRequest.status == JoinRequestStatus.PENDING,
            )
        ) or 0
        open_work = database.scalar(
            select(func.count(MaintenanceRequest.id)).where(
                MaintenanceRequest.organization_id == organization_id,
                MaintenanceRequest.status.in_(ACTIVE_STATUSES),
            )
        ) or 0
        context.facts.append(
            f"Workspace: {open_work} open maintenance requests, {pending_invites} invitations not yet accepted, "
            f"{waiting} people waiting for join approval."
        )
    return context


def _related(guides: list[Guide], group: str, skip: Guide | None = None) -> list[dict[str, str]]:
    return [
        {"title": g.title, "link": g.links[group]}
        for g in guides
        if g is not skip and group in g.links
    ]


STATUS_WORDS = ("my ", "status", "pending", "assigned", "open", "jobs", "how many", "waiting", "attention", "kab")


def guide_answer(question: str, context: AssistantContext, page: str | None = None) -> AssistantAnswer:
    group = role_group(context.role)
    guides = match(question, group)
    wants_status = any(w in question.lower() for w in STATUS_WORDS)
    if guides:
        best = guides[0]
        steps = list(best.for_group(group) or ())
        intro = f"Here's how to {best.title[0].lower() + best.title[1:]}:" if len(steps) > 1 else ""
        facts = context.facts if wants_status else []
        return AssistantAnswer(
            answer="\n\n".join(part for part in [intro, *facts] if part) or best.title,
            note=best.tip or None,
            mode="guide",
            suggestions=_related(guides[1:], group),
            steps=steps,
            title=best.title,
            link=best.links.get(group),
        )
    here = page_help(page, group)
    lines = list(context.facts)
    if here:
        lines.insert(0, f"You're on {here[0].title}. {here[1]}")
    topics = ", ".join(g.title.lower() for g in GUIDES if g.for_group(group))
    lines.append(f"I can walk you through: {topics}.")
    return AssistantAnswer(answer="\n\n".join(lines), mode="guide", suggestions=[])


def _system_prompt(context: AssistantContext, page: str | None) -> str:
    group = role_group(context.role)
    here = page_help(page, group)
    where = f"The user is on the page \"{here[0].title}\" ({page}). {here[1]}" if here else (
        f"The user is on {page}." if page else ""
    )
    return (
        "You are Harbour Assistant, the in-app guide for Harbour, a building and society operations app "
        "(maintenance requests, residents, staff, announcements, bookings, QR codes).\n"
        "Reply in the language the user writes in (Hindi, Hinglish and English are common).\n"
        "FORMAT: one short sentence, then the steps as a numbered list (1. 2. 3.), at most 6 steps. "
        "Put every menu item, page, section, field and button name in double asterisks exactly as written in "
        "the guide, e.g. **Room issues**, **Submit request**. No headings, no other markdown.\n"
        "Use only the menu names and steps from the guide below, which is written for this user's role; never "
        "invent buttons or pages. If something isn't in the guide, say Harbour doesn't do that yet and suggest "
        "asking the building manager. For questions about their own requests or jobs, use only the facts given; "
        "never invent request names, people, dates or counts. For emergencies (fire, gas leak, electric shock, "
        "flooding) tell them to call local emergency services and the guard first, then report it.\n"
        f"{where}\n\n"
        f"Guide for a {ROLE_NAMES[context.role]}:\n{guide_text_for_prompt(group)}"
    )


_NUMBERED = re.compile(r"^\s*(\d+)[.)]\s+(.*\S)\s*$")


def split_steps(text: str) -> tuple[str, list[str]]:
    """Pull a numbered list out of a reply so the app can show it as a checklist."""
    intro: list[str] = []
    steps: list[str] = []
    for line in text.splitlines():
        found = _NUMBERED.match(line)
        if found:
            steps.append(found.group(2))
        elif steps and line.strip() and not line.startswith(("-", "*")):
            steps[-1] += " " + line.strip()
        elif line.strip():
            intro.append(line.strip())
    if len(steps) < 2:
        return text.strip(), []
    return "\n".join(intro), steps


@dataclass(frozen=True)
class Provider:
    name: str  # "gemini", "groq" or "claude"
    label: str
    api_key: str
    base_url: str | None  # OpenAI-compatible base URL (None for Claude)
    default_model: str


# Free providers first: both have a free API tier (no card, no subscription).
FREE_PROVIDERS = {
    # Google AI Studio key. "gemini-flash-latest" always points at the current Flash model.
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-flash-latest"),
    # console.groq.com key. Fast open models (Llama, Qwen, GPT-OSS).
    "groq": ("Groq", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
}

# If the configured model was retired, pick the best live one by these hints.
_MODEL_HINTS = {
    "gemini": ("flash-lite", "flash"),
    "groq": ("llama-3.3-70b", "gpt-oss-120b", "llama", "qwen", "gpt-oss"),
}
_MODEL_SKIP = ("embed", "tts", "image", "audio", "live", "vision", "guard", "whisper", "native", "thinking", "exp")
_discovered_models: dict[str, str] = {}


def active_provider() -> Provider | None:
    """The first provider with a key set: Gemini, then Groq, then (paid) Claude."""
    choice = (settings.assistant_provider or "").strip().lower()
    keys = {
        "gemini": settings.gemini_api_key,
        "groq": settings.groq_api_key,
        "claude": settings.anthropic_api_key,
    }
    order = [choice] if choice in keys else ["gemini", "groq", "claude"]
    for name in order:
        key = (keys[name] or "").strip()
        if not key:
            continue
        if name == "claude":
            return Provider("claude", "Claude", key, None, "claude-opus-5-5")
        label, base_url, model = FREE_PROVIDERS[name]
        return Provider(name, label, key, base_url, model)
    return None


def _model_for(provider: Provider) -> str:
    return (settings.assistant_model or "").strip() or _discovered_models.get(provider.name) or provider.default_model


def _discover_model(provider: Provider) -> str | None:
    """Ask the provider which models exist and choose a suitable chat model."""
    import httpx

    try:
        response = httpx.get(
            f"{provider.base_url}/models",
            headers={"Authorization": f"Bearer {provider.api_key}"},
            timeout=15.0,
        )
        response.raise_for_status()
        ids = [str(item.get("id", "")).removeprefix("models/") for item in response.json().get("data", [])]
    except (httpx.HTTPError, ValueError):
        return None
    usable = [i for i in ids if i and not any(word in i.lower() for word in _MODEL_SKIP)]
    for hint in _MODEL_HINTS.get(provider.name, ()):
        matches = sorted((i for i in usable if hint in i.lower()), reverse=True)
        stable = [i for i in matches if "preview" not in i.lower()]
        if stable or matches:
            return (stable or matches)[0]
    return usable[0] if usable else None


def _openai_compatible_chat(provider: Provider, system: str, messages: list[dict]) -> str | None:
    """Gemini and Groq both speak the OpenAI chat-completions format."""
    import httpx

    def call(model: str) -> httpx.Response:
        return httpx.post(
            f"{provider.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {provider.api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "system", "content": system}, *messages],
                "max_tokens": 700,
                "temperature": 0.3,
            },
            timeout=30.0,
        )

    model = _model_for(provider)
    try:
        response = call(model)
        if response.status_code in (400, 404) and "model" in response.text.lower() and not settings.assistant_model:
            # The default model was renamed or retired: find a live one and retry once.
            replacement = _discover_model(provider)
            if replacement and replacement != model:
                logger.warning("Assistant: %s model %s unavailable, using %s", provider.label, model, replacement)
                _discovered_models[provider.name] = replacement
                response = call(replacement)
    except httpx.HTTPError as error:
        logger.error("Assistant: could not reach %s: %s", provider.label, type(error).__name__)
        return None
    if response.status_code == 429:
        logger.warning("Assistant: %s free-tier limit reached; using the built-in guide", provider.label)
        return None
    if response.status_code >= 400:
        logger.error("Assistant: %s error %s: %s", provider.label, response.status_code, response.text[:200])
        return None
    try:
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "content_filter":
            return None
        return (choice["message"].get("content") or "").strip() or None
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def _claude_chat(provider: Provider, system: str, messages: list[dict]) -> str | None:
    """Optional paid provider. Only used when ANTHROPIC_API_KEY is the key that is set."""
    import anthropic

    client = anthropic.Anthropic(api_key=provider.api_key, timeout=30.0, max_retries=1)
    try:
        response = client.beta.messages.create(
            model=_model_for(provider),
            max_tokens=1024,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=messages,
        )
    except anthropic.AuthenticationError:
        logger.error("Assistant: ANTHROPIC_API_KEY was rejected")
        return None
    except anthropic.RateLimitError:
        logger.warning("Assistant: rate limited by the Claude API")
        return None
    except anthropic.APIStatusError as error:
        logger.error("Assistant: Claude API error %s", error.status_code)
        return None
    except anthropic.APIConnectionError:
        logger.error("Assistant: could not reach the Claude API")
        return None
    if response.stop_reason == "refusal":
        return None
    return "".join(block.text for block in response.content if block.type == "text").strip() or None


def ai_answer(
    question: str, history: list[dict[str, str]], context: AssistantContext, page: str | None = None
) -> AssistantAnswer | None:
    """Ask the configured AI. Returns None when none is set or the call fails (caller uses the guide)."""
    provider = active_provider()
    if provider is None:
        return None
    facts = "\n".join(f"- {fact}" for fact in context.facts)
    messages: list[dict] = [
        {"role": m["role"], "content": m["content"]} for m in history[-6:] if m.get("content")
    ]
    messages.append(
        {
            "role": "user",
            "content": (
                f"<context>\nWorkspace: {context.organization_name}\nMy role: {ROLE_NAMES[context.role]}\n"
                f"{facts}\n</context>\n\n{question}"
            ),
        }
    )
    system = _system_prompt(context, page)
    if provider.name == "claude":
        text = _claude_chat(provider, system, messages)
    else:
        text = _openai_compatible_chat(provider, system, messages)
    if not text:
        return None
    group = role_group(context.role)
    guides = match(question, group)
    intro, steps = split_steps(text)
    best = guides[0] if guides and steps else None
    return AssistantAnswer(
        answer=intro,
        mode="ai",
        suggestions=_related(guides[1:] if best else guides, group),
        steps=steps,
        title=best.title if best else None,
        link=best.links.get(group) if best else None,
    )


def answer_question(
    database: Session,
    organization_id: int,
    user: User,
    question: str,
    history: list[dict[str, str]] | None = None,
    page: str | None = None,
) -> AssistantAnswer:
    context = build_context(database, organization_id, user)
    return ai_answer(question, history or [], context, page) or guide_answer(question, context, page)


def starter_questions(role: MembershipRole, page: str | None = None) -> list[str]:
    group = role_group(role)
    here = page_help(page, group)
    page_questions = list(here[0].starters) if here else []
    defaults = [q for q in DEFAULT_STARTERS[group] if q not in page_questions]
    return (page_questions + defaults)[:4]


def page_intro(role: MembershipRole, page: str | None) -> dict[str, str] | None:
    here = page_help(page, role_group(role))
    return {"title": here[0].title, "tip": here[1]} if here else None
