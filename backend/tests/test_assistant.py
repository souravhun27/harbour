"""Harbour Assistant: guide answers, privacy boundaries and the optional Claude mode."""

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus
from app.db.models import MaintenanceRequest, OrganizationMembership
from app.db.session import build_engine, get_db
from app.main import app
from app.services import assistant as assistant_service
from tests.test_invitations import SECRET, add_org, add_user, bearer


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'assistant-tests.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    for key in ("anthropic_api_key", "gemini_api_key", "groq_api_key", "assistant_provider", "assistant_model"):
        monkeypatch.setattr(settings, key, None)
    assistant_service._discovered_models.clear()

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def world(session_factory) -> dict[str, int]:
    with session_factory() as database:
        owner = add_user(database, "owner@example.test", "Owner")
        resident = add_user(database, "resident@example.test", "Asha Resident")
        neighbour = add_user(database, "neighbour@example.test", "Neighbour")
        outsider = add_user(database, "outsider@example.test", "Outsider")
        org, _ = add_org(database, "North", "north", owner, MembershipRole.OWNER)
        add_org(database, "South", "south", outsider, MembershipRole.MANAGER)
        for user in (resident, neighbour):
            database.add(
                OrganizationMembership(
                    organization_id=org.id, user_id=user.id,
                    role=MembershipRole.RESIDENT, status=MembershipStatus.ACTIVE,
                )
            )
        database.flush()
        database.add_all(
            [
                MaintenanceRequest(
                    organization_id=org.id, created_by=resident.id,
                    title="Kitchen tap leaking", description="Drips all night", category="Plumbing",
                ),
                MaintenanceRequest(
                    organization_id=org.id, created_by=neighbour.id,
                    title="Neighbour private issue", description="Secret", category="Other",
                ),
            ]
        )
        database.commit()
        return {"org": org.id, "owner": owner.id, "resident": resident.id, "outsider": outsider.id}


def ask(client, world, who, question, **extra):
    return client.post(
        f"/api/v1/organizations/{world['org']}/assistant",
        json={"question": question, **extra},
        headers=bearer(world[who]),
    )


def test_info_lists_role_starters_and_mode(client, world):
    response = client.get(f"/api/v1/organizations/{world['org']}/assistant", headers=bearer(world["resident"]))
    assert response.status_code == 200
    body = response.json()
    assert body["ai_enabled"] is False
    assert "What's the status of my complaints?" in body["starters"]


def test_guide_answers_how_to_with_a_page_link(client, world):
    response = ask(client, world, "resident", "How do I report a leak in my bathroom?")
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "guide"
    assert body["title"] == "Report a problem"
    assert body["link"] == "/app/resident"
    assert body["steps"][0] == "Open **Room issues** in the menu."
    assert any("**Submit request**" in step for step in body["steps"])


def test_status_question_uses_only_the_askers_own_reports(client, world):
    body = ask(client, world, "resident", "What is the status of my complaints?").json()
    assert "Kitchen tap leaking" in body["answer"]
    assert "Neighbour private issue" not in body["answer"]


def test_residents_do_not_get_manager_only_guides(client, world):
    body = ask(client, world, "resident", "how do I invite someone").json()
    assert "Invite someone" not in body["answer"]


def test_owner_sees_workspace_counts(client, world):
    body = ask(client, world, "owner", "What needs my attention, anything pending?").json()
    assert "2 open maintenance requests" in body["answer"]
    assert "waiting for join approval" in body["answer"]


def test_non_members_get_not_found(client, world):
    assert ask(client, world, "outsider", "hello").status_code == 404
    info = client.get(f"/api/v1/organizations/{world['org']}/assistant", headers=bearer(world["outsider"]))
    assert info.status_code == 404


def test_requires_sign_in(client, world):
    response = client.post(f"/api/v1/organizations/{world['org']}/assistant", json={"question": "hi"})
    assert response.status_code == 401


def test_rejects_empty_and_oversized_questions(client, world):
    assert ask(client, world, "resident", "").status_code == 422
    assert ask(client, world, "resident", "x" * 1001).status_code == 422


class _FakeMessages:
    def __init__(self, sink, reply="Open Spaces and tap Report an issue.", stop_reason="end_turn"):
        self.sink, self.reply, self.stop_reason = sink, reply, stop_reason

    def create(self, **kwargs):
        self.sink.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=self.reply)],
        )


def _fake_anthropic(monkeypatch, sink, **kwargs):
    import anthropic

    class FakeClient:
        def __init__(self, **_):
            self.beta = SimpleNamespace(messages=_FakeMessages(sink, **kwargs))

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")


def test_ai_mode_sends_only_permitted_facts(client, world, monkeypatch):
    sink: list[dict] = []
    _fake_anthropic(monkeypatch, sink)
    body = ask(
        client, world, "resident", "mera nal kab theek hoga?",
        history=[{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello!"}],
    ).json()
    assert body["mode"] == "ai"
    assert body["answer"] == "Open Spaces and tap Report an issue."
    assert body["steps"] == []
    sent = sink[0]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["fallbacks"] == "default"
    prompt = sent["messages"][-1]["content"]
    assert "Kitchen tap leaking" in prompt
    assert "Neighbour private issue" not in prompt
    assert [m["role"] for m in sent["messages"]] == ["user", "assistant", "user"]
    assert "Invite someone" not in sent["system"][0]["text"]


def test_ai_refusal_falls_back_to_guide(client, world, monkeypatch):
    sink: list[dict] = []
    _fake_anthropic(monkeypatch, sink, stop_reason="refusal")
    body = ask(client, world, "resident", "How do I book the clubhouse?").json()
    assert body["mode"] == "guide"
    assert any("**Request a time**" in step for step in body["steps"])


def test_match_guide_prefers_specific_entries():
    from app.services.assistant_guide import match

    assert match("invite link not working", "admin")[0].key == "invite-broken"
    assert match("how to add a resident", "manager")[0].key == "invite"
    assert match("my tap is not working", "resident")[0].key == "report"


class _FakeResponse:
    def __init__(self, status_code, data):
        self.status_code, self._data = status_code, data
        self.text = str(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx

            raise httpx.HTTPStatusError("error", request=None, response=None)  # type: ignore[arg-type]


def _chat(text):
    return _FakeResponse(200, {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})


def test_info_reports_free_provider(client, world, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "gsk-test")
    body = client.get(f"/api/v1/organizations/{world['org']}/assistant", headers=bearer(world["resident"])).json()
    assert body["ai_enabled"] is True
    assert body["provider"] == "Groq"


def test_gemini_is_preferred_and_gets_only_permitted_facts(client, world, monkeypatch):
    import httpx

    calls: list[dict] = []

    def fake_post(url, headers, json, timeout):
        calls.append({"url": url, "headers": headers, "json": json})
        return _chat("Room issues kholiye aur form bhariye.")

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-test")
    monkeypatch.setattr(settings, "groq_api_key", "groq-test")
    monkeypatch.setattr(settings, "anthropic_api_key", "claude-test")
    body = ask(client, world, "resident", "mera nal kab theek hoga?").json()
    assert body["mode"] == "ai"
    assert body["answer"] == "Room issues kholiye aur form bhariye."
    sent = calls[0]
    assert sent["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer gemini-test"
    assert sent["json"]["model"] == "gemini-flash-latest"
    assert sent["json"]["messages"][0]["role"] == "system"
    prompt = sent["json"]["messages"][-1]["content"]
    assert "Kitchen tap leaking" in prompt
    assert "Neighbour private issue" not in prompt


def test_retired_model_is_replaced_by_a_live_one(client, world, monkeypatch):
    import httpx

    models_seen: list[str] = []

    def fake_post(url, headers, json, timeout):
        models_seen.append(json["model"])
        if json["model"] == "llama-3.3-70b-versatile":
            return _FakeResponse(404, {"error": {"message": "The model does not exist"}})
        return _chat("Use Bookings in the menu.")

    def fake_get(url, headers, timeout):
        assert url == "https://api.groq.com/openai/v1/models"
        return _FakeResponse(200, {"data": [
            {"id": "whisper-large-v3"}, {"id": "llama-guard-4"}, {"id": "qwen3-32b"}, {"id": "llama-4-scout"},
        ]})

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(settings, "groq_api_key", "groq-test")
    body = ask(client, world, "resident", "How do I book the gym?").json()
    assert body["answer"] == "Use Bookings in the menu."
    assert models_seen == ["llama-3.3-70b-versatile", "llama-4-scout"]
    # Remembered for the next question.
    ask(client, world, "resident", "And the clubhouse?")
    assert models_seen[-1] == "llama-4-scout"


def test_free_tier_limit_falls_back_to_guide(client, world, monkeypatch):
    import httpx

    monkeypatch.setattr(httpx, "post", lambda *a, **k: _FakeResponse(429, {"error": "quota"}))
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-test")
    body = ask(client, world, "resident", "How do I book the clubhouse?").json()
    assert body["mode"] == "guide"
    assert any("**Request a time**" in step for step in body["steps"])


def test_network_error_falls_back_to_guide(client, world, monkeypatch):
    import httpx

    def boom(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "post", boom)
    monkeypatch.setattr(settings, "groq_api_key", "groq-test")
    body = ask(client, world, "resident", "How do I book the clubhouse?").json()
    assert body["mode"] == "guide" and body["steps"]


def test_provider_can_be_forced(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(settings, "groq_api_key", "q")
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "assistant_provider", "groq")
    assert assistant_service.active_provider().name == "groq"
    monkeypatch.setattr(settings, "assistant_provider", None)
    assert assistant_service.active_provider().name == "gemini"


def test_steps_use_each_roles_own_menu_names(client, world, session_factory):
    with session_factory() as database:
        from tests.test_invitations import add_user

        manager = add_user(database, "manager2@example.test", "Manager")
        database.add(
            OrganizationMembership(
                organization_id=world["org"], user_id=manager.id,
                role=MembershipRole.MANAGER, status=MembershipStatus.ACTIVE,
            )
        )
        database.commit()
        world["manager"] = manager.id
    owner = ask(client, world, "owner", "how do I invite a resident").json()
    manager = ask(client, world, "manager", "how do I invite a resident").json()
    assert owner["steps"][0] == "Open **Invite & join**."
    assert manager["steps"][0] == "Open **Members and invitations**."
    assert owner["link"] == manager["link"] == "/app/members"


def test_help_knows_which_page_you_are_on(client, world):
    info = client.get(
        f"/api/v1/organizations/{world['org']}/assistant",
        params={"page": "/app/spaces"},
        headers=bearer(world["resident"]),
    ).json()
    assert info["page"] == {"title": "Spaces & bookings", "tip": "Book the clubhouse, gym and other shared spaces here."}
    assert info["starters"][0] == "How do I book the clubhouse?"
    vague = ask(client, world, "resident", "hello", page="/app/spaces").json()
    assert vague["answer"].startswith("You're on Spaces & bookings.")


def test_ai_numbered_reply_becomes_a_checklist(client, world, monkeypatch):
    import httpx

    reply = "Sure, here's how:\n1. Open **Room issues**.\n2. Click **New maintenance request**.\n3. Click **Submit request**."
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _chat(reply))
    monkeypatch.setattr(settings, "gemini_api_key", "gemini-test")
    body = ask(client, world, "resident", "How do I report a leak?", page="/app/resident").json()
    assert body["mode"] == "ai"
    assert body["answer"] == "Sure, here's how:"
    assert body["steps"] == ["Open **Room issues**.", "Click **New maintenance request**.", "Click **Submit request**."]
    assert body["title"] == "Report a problem" and body["link"] == "/app/resident"


def test_every_guide_link_is_a_real_app_page():
    from app.services.assistant_guide import GUIDES

    known = ("/app/resident", "/app/staff", "/app/manager", "/app/members", "/app/spaces", "/app/qr-codes",
             "/app/buildings", "/app/messages", "/app/information", "/app/analytics", "/app/account",
             "/app/announcements", "/app/announcements/manage", "/app/org-admin?section=")
    for guide in GUIDES:
        for link in guide.links.values():
            assert link.startswith(known), link
