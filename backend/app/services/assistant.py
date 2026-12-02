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


@dataclass(frozen=True)
class GuideEntry:
    key: str
    title: str
    answer: str
    keywords: tuple[str, ...]
    roles: frozenset[MembershipRole] = frozenset(MembershipRole)
    link: str | None = None


GUIDE: tuple[GuideEntry, ...] = (
    GuideEntry(
        "report",
        "Report a problem",
        "Open Room issues (your dashboard) and fill in \"Report a maintenance issue\": pick the place, add a "
        "short title, what's wrong and a photo if you can. You'll see every status change (Open → Assigned → "
        "In progress → Completed) and get a notification. Anyone can also scan a room's QR code to report "
        "without signing in.",
        ("report", "complaint", "issue", "problem", "broken", "leak", "repair", "fix", "maintenance", "not working"),
        link="/app",
    ),
    GuideEntry(
        "track",
        "Follow my requests",
        "Room issues (your dashboard) lists every request you reported with its current status; My request "
        "history has the older ones. Open one to read work notes and its timeline. Visitors who reported through a QR code can follow theirs at /track with the ticket number.",
        ("status", "track", "update", "progress", "my request", "my complaint", "when", "ticket"),
        link="/app",
    ),
    GuideEntry(
        "invite",
        "Invite someone",
        "Open Members and invitations → Invite someone. Enter their email, pick the position (resident, staff, manager…) and, "
        "for residents, their flat. Harbour shows a link: if email isn't set up, copy it and send it on "
        "WhatsApp or SMS. Links last 7 days; use Resend in the list if one expires.",
        ("invite", "invitation", "add member", "add a member", "add resident", "add a resident", "add staff",
         "new resident", "new member", "onboard", "link"),
        roles=frozenset(MANAGING_ROLES),
        link="/app/members",
    ),
    GuideEntry(
        "invite-broken",
        "Invite link says it isn't valid",
        "An invite link stops working if it expired (7 days), was revoked or replaced by a resend, or was already "
        "used. On a free host with no database configured, a restart also wipes it. Ask the inviter to Resend from "
        "Members and invitations; the owner should connect a free PostgreSQL (DATABASE_URL) so links survive restarts.",
        ("invalid", "not valid", "expired", "invite link", "link not working", "not working", "invite not working", "stopped working", "doesn't work"),
    ),
    GuideEntry(
        "join",
        "Join with a code / approve joiners",
        "Residents can join at /join with the building's join code; they wait until a manager approves them. "
        "Managers see them under Members and invitations → Waiting for your approval and can Approve or Decline.",
        ("join", "join code", "approve", "approval", "pending", "waiting", "request to join"),
    ),
    GuideEntry(
        "assign",
        "Assign and progress work",
        "Managers open a request on the dashboard and assign it to a technician or team. Staff see assigned jobs "
        "on their dashboard: Accept, mark In progress, add work notes and photos, then Complete.",
        ("assign", "technician", "staff", "job", "work", "accept", "complete", "close", "team"),
        roles=frozenset(MANAGING_ROLES | {MembershipRole.STAFF}),
        link="/app",
    ),
    GuideEntry(
        "announce",
        "Announcements",
        "Managers post notices under Manage announcements (water cuts, lift service, events) and can pin them. "
        "Everyone reads them under Announcements and gets a notification.",
        ("announce", "announcement", "notice", "news", "circular", "update everyone"),
        link="/app/announcements",
    ),
    GuideEntry(
        "booking",
        "Book a common space",
        "Open Bookings in the menu (Spaces & bookings for managers), choose a bookable area like the clubhouse "
        "or gym, and pick a free slot.",
        ("book", "booking", "reserve", "clubhouse", "gym", "slot", "hall"),
        link="/app/spaces#bookings",
    ),
    GuideEntry(
        "qr",
        "QR codes",
        "Managers create QR codes for rooms and equipment under Room and asset QR codes and print them. Scanning one opens a "
        "report form for that exact place, with no sign-in needed.",
        ("qr", "scan", "sticker", "print"),
        link="/app/qr-codes",
    ),
    GuideEntry(
        "buildings",
        "Set up towers, floors and flats",
        "Owners and managers add towers, floors and flats under Buildings, then link residents to their flat.",
        ("building", "tower", "floor", "flat", "room", "setup", "set up", "unit"),
        roles=frozenset(MANAGING_ROLES),
        link="/app/buildings",
    ),
    GuideEntry(
        "messages",
        "Messages",
        "Use Messages to talk to the management team about anything that isn't a repair.",
        ("message", "chat", "contact", "talk", "ask manager"),
        link="/app/messages",
    ),
    GuideEntry(
        "password",
        "Password and sign-in",
        "Use \"Forgot password\" on the sign-in page. If email isn't set up on this server, ask a manager to "
        "help. You can change your details under My account.",
        ("password", "login", "sign in", "forgot", "reset", "account"),
        link="/app/account",
    ),
    GuideEntry(
        "email",
        "Emails aren't arriving",
        "The server needs an email service. On free hosting like Render, SMTP (Gmail) is blocked, so set "
        "BREVO_API_KEY and EMAIL_FROM (Brevo is free and sends over HTTPS). Until then, share links yourself.",
        ("email", "mail", "smtp", "not receiving", "didn't get", "inbox", "brevo"),
        roles=frozenset(ADMIN_ROLES | {MembershipRole.MANAGER}),
    ),
    GuideEntry(
        "analytics",
        "Reports and analytics",
        "Analytics shows open vs. completed work, response times and busy areas, so you can spot repeat problems.",
        ("analytics", "report card", "stats", "statistics", "performance", "how many", "dashboard numbers"),
        roles=frozenset(MANAGING_ROLES),
        link="/app/analytics",
    ),
)


@dataclass
class AssistantContext:
    organization_name: str
    role: MembershipRole
    user_name: str
    facts: list[str] = field(default_factory=list)


@dataclass
class AssistantAnswer:
    answer: str
    mode: str  # "ai" or "guide"
    suggestions: list[dict[str, str]]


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


_WORD = re.compile(r"[a-z0-9]+")


def match_guide(question: str, role: MembershipRole, limit: int = 3) -> list[GuideEntry]:
    text = question.lower()
    words = set(_WORD.findall(text))
    scored: list[tuple[int, int, GuideEntry]] = []
    for index, entry in enumerate(GUIDE):
        if role not in entry.roles:
            continue
        score = 0
        for keyword in entry.keywords:
            if " " in keyword:
                score += 5 if keyword in text else 0
            elif keyword in words or any(w.startswith(keyword) for w in words if len(keyword) > 4):
                score += 2
        if score:
            scored.append((score, -index, entry))
    scored.sort(reverse=True)
    return [entry for _, _, entry in scored[:limit]]


def _suggestions(entries: list[GuideEntry]) -> list[dict[str, str]]:
    return [{"title": e.title, "link": e.link} for e in entries if e.link]


def guide_answer(question: str, context: AssistantContext) -> AssistantAnswer:
    entries = match_guide(question, context.role)
    status_words = {"my", "status", "pending", "assigned", "open", "jobs", "how many", "waiting"}
    wants_status = any(w in question.lower() for w in status_words)
    parts: list[str] = []
    if entries:
        parts.append(entries[0].answer)
        if len(entries) > 1:
            parts.append("Related: " + ", ".join(e.title for e in entries[1:]) + ".")
    if wants_status or not entries:
        parts.extend(context.facts)
    if not entries:
        topics = ", ".join(e.title.lower() for e in GUIDE if context.role in e.roles)
        parts.append(f"I can help with: {topics}.")
    return AssistantAnswer(answer="\n\n".join(parts), mode="guide", suggestions=_suggestions(entries))


def _system_prompt(context: AssistantContext) -> str:
    guide = "\n".join(
        f"- {e.title}{f' (page: {e.link})' if e.link else ''}: {e.answer}"
        for e in GUIDE
        if context.role in e.roles
    )
    return (
        "You are Harbour Assistant, the in-app helper for Harbour, a building and society operations app "
        "(maintenance requests, residents, staff, announcements, bookings, QR codes).\n"
        "Answer in the language the user writes in (Hindi, Hinglish and English are common). Keep answers short "
        "and practical: two to five sentences or a short numbered list, plain text, no markdown headings. "
        "Point to the page to open when one fits. Only describe features that are in the guide below; if "
        "something isn't covered, say Harbour doesn't do that yet and suggest asking the building manager. "
        "Never invent request numbers, people, dates or counts: use only the facts given. For emergencies "
        "(fire, gas leak, electric shock, flooding) tell them to call local emergency services and the guard "
        "first, then report it.\n\n"
        f"How Harbour works (guide for a {ROLE_NAMES[context.role]}):\n{guide}"
    )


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


def ai_answer(question: str, history: list[dict[str, str]], context: AssistantContext) -> AssistantAnswer | None:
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
    system = _system_prompt(context)
    if provider.name == "claude":
        text = _claude_chat(provider, system, messages)
    else:
        text = _openai_compatible_chat(provider, system, messages)
    if not text:
        return None
    return AssistantAnswer(
        answer=text,
        mode="ai",
        suggestions=_suggestions(match_guide(question, context.role)),
    )


def answer_question(
    database: Session,
    organization_id: int,
    user: User,
    question: str,
    history: list[dict[str, str]] | None = None,
) -> AssistantAnswer:
    context = build_context(database, organization_id, user)
    return ai_answer(question, history or [], context) or guide_answer(question, context)


def starter_questions(role: MembershipRole) -> list[str]:
    if role in ADMIN_ROLES:
        return ["What needs my attention?", "How do I invite a resident?", "Why are emails not arriving?"]
    if role == MembershipRole.MANAGER:
        return ["How do I assign a job?", "How do I invite a resident?", "How do I post a notice?"]
    if role == MembershipRole.STAFF:
        return ["What jobs are assigned to me?", "How do I complete a job?", "How do I add a photo?"]
    return ["What's the status of my complaints?", "How do I report a leak?", "How do I book the clubhouse?"]
