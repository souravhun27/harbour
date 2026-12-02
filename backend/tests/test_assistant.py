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
    monkeypatch.setattr(settings, "anthropic_api_key", None)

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
    assert "Report a maintenance issue" in body["answer"]
    assert {"title": "Report a problem", "link": "/app"} in body["suggestions"]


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
    assert body == {"answer": "Open Spaces and tap Report an issue.", "mode": "ai", "suggestions": []}
    sent = sink[0]
    assert sent["model"] == settings.assistant_model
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
    assert "bookable" in body["answer"]


def test_match_guide_prefers_specific_entries():
    entries = assistant_service.match_guide("invite link not working", MembershipRole.OWNER)
    assert entries[0].key == "invite-broken"
