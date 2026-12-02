from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType
from app.db.models import (
    ConversationMessage,
    DashboardLayout,
    InformationFieldValue,
    Notification,
    Organization,
    OrganizationMembership,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "phase-fourteen-tests-use-a-secret-with-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase14.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)

    def override() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def world(session_factory) -> dict[str, int]:
    with session_factory() as database:
        password = hash_password("phase-fourteen-password")

        def user(email: str, *, platform: bool = False) -> User:
            row = User(
                email=email,
                full_name=email.split("@")[0].title(),
                password_hash=password,
                is_active=True,
                is_platform_admin=platform,
            )
            database.add(row)
            database.flush()
            return row

        org = Organization(name="Harbor Hotel", slug="harbor-hotel", organization_type=OrganizationType.HOTEL)
        other = Organization(name="Other Org", slug="other-org", organization_type=OrganizationType.RESIDENTIAL)
        database.add_all([org, other])
        database.flush()
        ids: dict[str, int] = {"org": org.id, "other": other.id}
        people = {
            "manager": (org, MembershipRole.MANAGER),
            "second_manager": (org, MembershipRole.MANAGER),
            "resident": (org, MembershipRole.RESIDENT),
            "resident2": (org, MembershipRole.RESIDENT),
            "staff": (org, MembershipRole.STAFF),
            "other_manager": (other, MembershipRole.MANAGER),
            "other_resident": (other, MembershipRole.RESIDENT),
        }
        for key, (organization, role) in people.items():
            row = user(f"{key}@p14.test")
            ids[key] = row.id
            database.add(
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=row.id,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        ids["platform"] = user("platform@p14.test", platform=True).id
        database.commit()
        return ids


def headers(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": "Bearer " + token}


def url(org: int, suffix: str) -> str:
    return f"/api/v1/organizations/{org}/{suffix}"


def hq_url(org: int, suffix: str) -> str:
    return f"/api/v1/platform/organizations/{org}/{suffix}"


def widgets(response) -> list[str]:
    return [item["widget"] for item in response.json()["sections"] if item["visible"]]


# ---------------------------------------------------------------- dashboards
def test_default_dashboards_follow_preset_and_role(client, world) -> None:
    org = world["org"]
    resident = client.get(url(org, "dashboard"), headers=headers(world["resident"])).json()
    assert resident["preset"] == "hospitality"
    assert resident["labels"]["resident_term"] == "Guest"
    visible = [item["widget"] for item in resident["sections"] if item["visible"]]
    assert visible[0] == "information"
    assert "members" not in visible
    manager = widgets(client.get(url(org, "dashboard"), headers=headers(world["manager"])))
    assert "members" in manager
    assert "dashboard_settings" not in manager
    staff = widgets(client.get(url(org, "dashboard"), headers=headers(world["staff"])))
    assert "conversations" not in staff and "bookings" not in staff


def test_dashboard_requires_membership_and_is_tenant_scoped(client, world) -> None:
    org = world["org"]
    assert client.get(url(org, "dashboard"), headers=headers(world["other_resident"])).status_code == 403
    assert client.get(url(org, "dashboard"), headers=headers(world["platform"])).status_code == 403
    assert client.get(url(org, "experience"), headers=headers(world["platform"])).status_code == 403
    assert client.get(url(org, "dashboard")).status_code == 401


def test_only_harbour_hq_configures_experience(client, world, session_factory) -> None:
    from app.db.models import PlatformAuditLog

    org = world["org"]
    body = {"sections": [{"widget": "maintenance", "visible": True}]}
    for actor in ("resident", "staff", "other_manager"):
        assert client.get(url(org, "experience"), headers=headers(world[actor])).status_code == 403
        assert client.put(url(org, "experience/layouts/RESIDENT"), json=body, headers=headers(world[actor])).status_code == 403
    # Managers can still read the setup but can no longer change any of it.
    manager = headers(world["manager"])
    assert client.get(url(org, "experience"), headers=manager).status_code == 200
    refused = [
        client.put(url(org, "experience/layouts/RESIDENT"), json=body, headers=manager),
        client.post(url(org, "experience/layouts/RESIDENT/publish"), headers=manager),
        client.post(url(org, "experience/layouts/RESIDENT/reset"), headers=manager),
        client.patch(url(org, "experience/settings"), json={"disabled_features": ["spaces"]}, headers=manager),
        client.post(url(org, "experience/preset"), json={"preset": "commercial"}, headers=manager),
    ]
    for response in refused:
        assert response.status_code == 403
        assert "Harbour team" in response.json()["detail"]
    # Workspace members can't reach the HQ endpoints either.
    assert client.get(hq_url(org, "experience"), headers=manager).status_code == 403
    assert client.put(hq_url(org, "experience/layouts/RESIDENT"), json=body, headers=manager).status_code == 403
    # Harbour HQ can, and every change is audit-logged.
    hq = headers(world["platform"])
    assert client.get(hq_url(org, "experience"), headers=hq).status_code == 200
    assert client.put(hq_url(org, "experience/layouts/RESIDENT"), json=body, headers=hq).status_code == 200
    assert client.post(hq_url(org, "experience/layouts/RESIDENT/publish"), headers=hq).status_code == 200
    assert client.get(hq_url(999999, "experience"), headers=hq).status_code == 404
    with session_factory() as database:
        actions = database.scalars(
            select(PlatformAuditLog.action).where(PlatformAuditLog.entity_type == "DASHBOARD_EXPERIENCE")
        ).all()
        assert actions == ["DASHBOARD_DRAFT_SAVED", "DASHBOARD_PUBLISHED"]


def test_layout_validation_rejects_unsafe_and_unauthorized_widgets(client, world) -> None:
    org, manager = world["org"], headers(world["platform"])
    path = hq_url(org, "experience/layouts/RESIDENT")
    cases = [
        [{"widget": "<script>", "visible": True}],
        [{"widget": "members", "visible": True}],
        [{"widget": "maintenance", "visible": True}, {"widget": "maintenance", "visible": True}],
        [{"widget": "maintenance", "visible": False}],
        [{"widget": "maintenance", "visible": True, "title": "<b>x</b>"}],
        [{"widget": "maintenance", "visible": True, "html": "<b>"}],
    ]
    for sections in cases:
        assert client.put(path, json={"sections": sections}, headers=manager).status_code in {422}, sections


def test_draft_is_not_live_until_published_and_reset_restores_preset(client, world) -> None:
    org, manager, resident = world["org"], headers(world["platform"]), headers(world["resident"])
    sections = [
        {"widget": "announcements", "visible": True, "title": "House news"},
        {"widget": "maintenance", "visible": True},
        {"widget": "information", "visible": False},
    ]
    saved = client.put(hq_url(org, "experience/layouts/RESIDENT"), json={"sections": sections}, headers=manager)
    assert saved.status_code == 200
    assert saved.json()["layouts"]["RESIDENT"]["has_unpublished_changes"] is True
    assert widgets(client.get(url(org, "dashboard"), headers=resident))[0] == "information"

    assert client.post(hq_url(org, "experience/layouts/RESIDENT/publish"), headers=manager).status_code == 200
    live = client.get(url(org, "dashboard"), headers=resident)
    assert widgets(live) == ["announcements", "maintenance"]
    assert live.json()["sections"][0]["label"] == "House news"

    reset = client.post(hq_url(org, "experience/layouts/RESIDENT/reset"), headers=manager)
    assert reset.status_code == 200
    assert widgets(client.get(url(org, "dashboard"), headers=resident))[0] == "information"


def test_corrupted_published_layout_recovers_to_defaults(client, world, session_factory) -> None:
    org = world["org"]
    client.get(url(org, "experience"), headers=headers(world["manager"]))
    with session_factory() as database:
        row = database.scalar(
            select(DashboardLayout).where(
                DashboardLayout.organization_id == org, DashboardLayout.role == "RESIDENT"
            )
        )
        row.published = [{"widget": "members", "visible": True}, "junk", {"widget": "gone"}]
        database.commit()
    response = client.get(url(org, "dashboard"), headers=headers(world["resident"]))
    assert response.status_code == 200
    visible = widgets(response)
    assert visible and "members" not in visible


def test_disabled_feature_is_hidden_and_labels_are_validated(client, world) -> None:
    org, manager = world["org"], headers(world["platform"])
    ok = client.patch(
        hq_url(org, "experience/settings"),
        json={"labels": {"resident_term": "Traveler"}, "disabled_features": ["spaces"]},
        headers=manager,
    )
    assert ok.status_code == 200
    dashboard = client.get(url(org, "dashboard"), headers=headers(world["resident"])).json()
    assert dashboard["labels"]["resident_term"] == "Traveler"
    assert all(item["widget"] != "spaces" or not item["visible"] for item in dashboard["sections"])
    for payload in ({"labels": {"resident_term": "<b>"}}, {"labels": {"nope": "x"}}, {"disabled_features": ["bogus"]}):
        assert client.patch(hq_url(org, "experience/settings"), json=payload, headers=manager).status_code == 422


def test_personal_rearranging_is_removed_and_old_preferences_are_ignored(client, world, session_factory) -> None:
    from app.db.models import UserDashboardPreference

    org = world["org"]
    resident = headers(world["resident"])
    base = widgets(client.get(url(org, "dashboard"), headers=resident))
    mine = [{"widget": "announcements", "visible": True}, {"widget": "information", "visible": False}]
    refused = client.put(url(org, "dashboard/preferences"), json={"sections": mine}, headers=resident)
    assert refused.status_code == 403
    assert "Harbour team" in refused.json()["detail"]
    # A layout saved before this change no longer overrides the HQ layout.
    with session_factory() as database:
        database.add(UserDashboardPreference(organization_id=org, user_id=world["resident"], layout=mine))
        database.commit()
    dashboard = client.get(url(org, "dashboard"), headers=resident)
    assert widgets(dashboard) == base
    assert dashboard.json()["has_personal_preferences"] is False
    assert client.delete(url(org, "dashboard/preferences"), headers=resident).status_code == 200


def test_preset_change_previews_then_preserves_custom_work(client, world, session_factory) -> None:
    org, manager, hq = world["org"], headers(world["manager"]), headers(world["platform"])
    custom = [{"widget": "announcements", "visible": True}, {"widget": "maintenance", "visible": True}]
    client.put(hq_url(org, "experience/layouts/RESIDENT"), json={"sections": custom}, headers=hq)
    client.patch(hq_url(org, "experience/settings"), json={"labels": {"maintenance": "Fix it"}}, headers=hq)
    field = client.post(
        url(org, "information/fields"),
        json={"key": "wifi_name", "label": "Wi-Fi", "field_type": "SHORT_TEXT"},
        headers=manager,
    ).json()
    client.put(url(org, f"information/fields/{field['id']}/value"), json={"value": "Harbor"}, headers=manager)

    preview = client.post(hq_url(org, "experience/preset"), json={"preset": "commercial"}, headers=hq)
    assert preview.status_code == 200 and preview.json()["applied"] is False
    assert client.get(hq_url(org, "experience"), headers=hq).json()["preset"] == "hospitality"
    assert client.post(hq_url(org, "experience/preset"), json={"preset": "commercial", "strategy": "keep"}, headers=hq).status_code == 422
    assert client.post(hq_url(org, "experience/preset"), json={"preset": "nope", "strategy": "keep", "confirm": True}, headers=hq).status_code == 422

    kept = client.post(
        hq_url(org, "experience/preset"),
        json={"preset": "commercial", "strategy": "keep", "confirm": True},
        headers=hq,
    )
    assert kept.status_code == 200 and kept.json()["applied"] is True
    experience = client.get(hq_url(org, "experience"), headers=hq).json()
    assert experience["preset"] == "commercial"
    assert experience["labels"] == {"maintenance": "Fix it"}
    assert [s["widget"] for s in experience["layouts"]["RESIDENT"]["draft"] if s["visible"]] == ["announcements", "maintenance"]
    with session_factory() as database:
        assert database.scalar(select(func.count()).select_from(InformationFieldValue)) == 1

    client.post(
        hq_url(org, "experience/preset"),
        json={"preset": "co_living", "strategy": "reset", "confirm": True},
        headers=hq,
    )
    reset = client.get(hq_url(org, "experience"), headers=hq).json()
    assert reset["labels"] == {}
    assert reset["layouts"]["RESIDENT"]["draft"][0]["widget"] == "announcements"


# ---------------------------------------------------------------- conversations
def start(client, world, actor="resident", org=None, subject="Heating question", body="Is the heating on?"):
    return client.post(
        url(org or world["org"], "conversations"),
        json={"subject": subject, "body": body},
        headers=headers(world[actor]),
    )


def test_resident_conversation_lifecycle_and_notifications(client, world, session_factory) -> None:
    org = world["org"]
    created = start(client, world)
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    assert created.json()["messages"][0]["is_mine"] is True

    with session_factory() as database:
        rows = database.scalars(select(Notification).where(Notification.resource_type == "CONVERSATION")).all()
        assert {row.recipient_user_id for row in rows} == {world["manager"], world["second_manager"]}
        assert all(row.destination == f"/app/messages/{conversation_id}" for row in rows)

    manager = headers(world["manager"])
    listing = client.get(url(org, "conversations"), headers=manager).json()
    assert listing["total"] == 1 and listing["items"][0]["unread"] is True
    assert client.get(url(org, "conversations/unread-count"), headers=manager).json() == {"unread_count": 1}
    detail = client.get(url(org, f"conversations/{conversation_id}"), headers=manager)
    assert detail.status_code == 200 and detail.json()["messages"][0]["is_mine"] is False
    assert client.get(url(org, "conversations/unread-count"), headers=manager).json() == {"unread_count": 0}
    assert client.get(url(org, "conversations/unread-count"), headers=headers(world["second_manager"])).json() == {"unread_count": 1}

    reply = client.post(url(org, f"conversations/{conversation_id}/messages"), json={"body": "Yes, it is."}, headers=manager)
    assert reply.status_code == 200 and len(reply.json()["messages"]) == 2
    with session_factory() as database:
        resident_notes = database.scalars(
            select(Notification).where(
                Notification.resource_type == "CONVERSATION",
                Notification.recipient_user_id == world["resident"],
            )
        ).all()
        assert len(resident_notes) == 1
        keys = database.scalars(select(Notification.event_key).where(Notification.resource_type == "CONVERSATION")).all()
        assert len(keys) == len(set(keys)) == 3
    assert client.get(url(org, "conversations/unread-count"), headers=headers(world["resident"])).json() == {"unread_count": 1}

    resolved = client.post(url(org, f"conversations/{conversation_id}/resolve"), headers=manager)
    assert resolved.json()["status"] == "RESOLVED"
    assert client.post(url(org, f"conversations/{conversation_id}/messages"), json={"body": "late"}, headers=manager).status_code == 422
    follow_up = client.post(url(org, f"conversations/{conversation_id}/messages"), json={"body": "Thanks!"}, headers=headers(world["resident"]))
    assert follow_up.json()["status"] == "OPEN"
    assert client.post(url(org, f"conversations/{conversation_id}/resolve"), headers=headers(world["resident"])).status_code == 403
    assert client.post(url(org, f"conversations/{conversation_id}/reopen"), headers=manager).status_code == 200


def test_conversation_isolation_between_residents_staff_and_tenants(client, world) -> None:
    org = world["org"]
    conversation_id = start(client, world).json()["id"]
    other_resident = headers(world["resident2"])
    assert client.get(url(org, f"conversations/{conversation_id}"), headers=other_resident).status_code == 404
    assert client.post(url(org, f"conversations/{conversation_id}/messages"), json={"body": "hi"}, headers=other_resident).status_code == 404
    assert client.get(url(org, "conversations"), headers=other_resident).json()["total"] == 0
    assert client.get(url(org, "conversations"), headers=headers(world["staff"])).status_code == 403
    assert start(client, world, "staff").status_code == 403
    assert start(client, world, "manager").status_code == 403
    outsider_manager = headers(world["other_manager"])
    assert client.get(url(org, f"conversations/{conversation_id}"), headers=outsider_manager).status_code == 403
    assert client.get(url(world["other"], f"conversations/{conversation_id}"), headers=outsider_manager).status_code == 404
    assert client.get(url(org, "conversations"), headers=headers(world["platform"])).status_code == 403
    assert start(client, world, "other_resident").status_code == 403


def test_conversation_input_is_validated(client, world, session_factory) -> None:
    org = world["org"]
    resident = headers(world["resident"])
    for payload in (
        {"subject": " ", "body": "x"},
        {"subject": "x", "body": "   "},
        {"subject": "x", "body": "y" * 2001},
        {"subject": "x", "body": "ok", "attachment": "file.png"},
    ):
        assert client.post(url(org, "conversations"), json=payload, headers=resident).status_code == 422
    conversation_id = start(client, world).json()["id"]
    assert client.post(url(org, f"conversations/{conversation_id}/messages"), json={"body": " "}, headers=resident).status_code == 422
    with session_factory() as database:
        assert database.scalar(select(func.count()).select_from(ConversationMessage)) == 1


# ---------------------------------------------------------------- information hub
def test_contact_and_section_audience_visibility(client, world) -> None:
    org, manager = world["org"], headers(world["manager"])

    def contact(name: str, audience: str, category: str = "MEDICAL") -> None:
        response = client.post(
            url(org, "information/contacts"),
            json={"display_name": name, "category": category, "audience": audience, "is_published": True, "location": "Ground floor"},
            headers=manager,
        )
        assert response.status_code == 201, response.text

    contact("Clinic", "ALL", "EMERGENCY")
    contact("Resident desk", "RESIDENTS", "HOUSEKEEPING")
    contact("Staff line", "STAFF")
    contact("Managers only", "MANAGERS")
    client.post(
        url(org, "information/sections"),
        json={"section_type": "POLICY", "title": "Staff rota", "content": "Internal", "audience": "STAFF", "is_published": True},
        headers=manager,
    )

    def seen(actor: str) -> tuple[set[str], set[str]]:
        data = client.get(url(org, "information"), headers=headers(world[actor])).json()
        return {c["display_name"] for c in data["contacts"]}, {s["title"] for s in data["sections"]}

    assert seen("resident") == ({"Clinic", "Resident desk"}, set())
    assert seen("staff") == ({"Clinic", "Staff line"}, {"Staff rota"})
    assert seen("manager")[0] == {"Clinic", "Managers only"}
    manage = client.get(url(org, "information/manage"), headers=manager).json()
    assert len(manage["contacts"]) == 4
    assert client.post(
        url(org, "information/contacts"),
        json={"display_name": "Bad", "category": "OTHER", "audience": "EVERYONE"},
        headers=manager,
    ).status_code == 422


def test_custom_fields_validate_filter_and_preserve_values(client, world) -> None:
    org, manager, resident = world["org"], headers(world["manager"]), headers(world["resident"])

    def create(key: str, field_type: str, **extra):
        return client.post(
            url(org, "information/fields"),
            json={"key": key, "label": key.title(), "field_type": field_type, **extra},
            headers=manager,
        )

    created = {
        key: create(key, kind, **extra).json()
        for key, kind, extra in (
            ("phone", "PHONE", {}),
            ("email", "EMAIL", {}),
            ("site", "URL", {}),
            ("open", "BOOLEAN", {}),
            ("since", "DATE", {}),
            ("secret", "SHORT_TEXT", {"audience": "MANAGERS"}),
            ("code", "SHORT_TEXT", {"is_required": True}),
        )
    }
    assert create("phone", "PHONE").status_code == 422
    assert create("Bad Key", "PHONE").status_code == 422
    assert create("x", "HTML").status_code == 422

    def put(key: str, value):
        return client.put(url(org, f"information/fields/{created[key]['id']}/value"), json={"value": value}, headers=manager)

    for key, bad in (("phone", "abc"), ("email", "nope"), ("site", "javascript:alert(1)"), ("open", "maybe"), ("since", "31/12/2025"), ("code", "")):
        assert put(key, bad).status_code == 422, key
    for key, good in (("phone", "+1 555 123 4567"), ("email", "Desk@Example.com"), ("site", "https://example.com"), ("open", "TRUE"), ("since", "2025-12-31"), ("secret", "gate 4"), ("code", "A1")):
        assert put(key, good).status_code == 200, key
    assert put("email", "Desk@Example.com").json()["value"] == "desk@example.com"

    visible = {f["key"] for f in client.get(url(org, "information/fields"), headers=resident).json()}
    assert "secret" not in visible and {"phone", "email", "code"} <= visible
    assert {f["key"] for f in client.get(url(org, "information/fields"), headers=headers(world["staff"])).json()} == visible
    assert client.get(url(org, "information/fields/manage"), headers=resident).status_code == 403
    assert client.put(url(org, f"information/fields/{created['phone']['id']}/value"), json={"value": "+1 555 123 4567"}, headers=resident).status_code == 403
    assert client.get(url(org, "information/fields"), headers=headers(world["other_resident"])).status_code == 403

    archived = client.patch(url(org, f"information/fields/{created['phone']['id']}"), json={"is_archived": True, "label": "Renamed"}, headers=manager)
    assert archived.status_code == 200 and archived.json()["value"] == "+1 555 123 4567"
    assert "phone" not in {f["key"] for f in client.get(url(org, "information/fields"), headers=resident).json()}
    managed = {f["key"]: f for f in client.get(url(org, "information/fields/manage"), headers=manager).json()}
    assert managed["phone"]["value"] == "+1 555 123 4567" and managed["phone"]["label"] == "Renamed"
    restored = client.patch(url(org, f"information/fields/{created['phone']['id']}"), json={"is_archived": False}, headers=manager)
    assert restored.json()["value"] == "+1 555 123 4567"
    assert client.patch(url(org, f"information/fields/{created['phone']['id']}"), json={"key": "new"}, headers=manager).status_code == 422
    other_manager = headers(world["other_manager"])
    assert client.patch(url(world["other"], f"information/fields/{created['phone']['id']}"), json={"label": "x"}, headers=other_manager).status_code == 404
