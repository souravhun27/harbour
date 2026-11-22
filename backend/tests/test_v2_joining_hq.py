"""Harbour v2 joining and HQ door.

* Invites carry the new member's area (managers, staff), team (staff) and flat
  (residents); nobody can hand out more than their own area.
* Residents are linked to a flat; join codes create join requests a manager in
  charge of that flat approves.
* Harbour HQ signs in at /hq with an authenticator code; only that session
  reaches the HQ console. HQ sets plans by hand.
* Public pages: branded workspace page and QR ticket tracking.
"""
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core import rate_limit, totp
from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType, RoomType, ScopeKind
from app.db.models import (
    Building,
    JoinCode,
    MembershipScope,
    Organization,
    OrganizationMembership,
    Room,
    TeamMember,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app
from app.services import qr_codes

SECRET = "v2-joining-tests-use-a-secret-with-at-least-32-bytes!!"
O = "/api/v1/organizations"
PASSWORD = "joining-test-password"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'v2_joining.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch, tmp_path) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "private-storage")
    rate_limit._limiter.reset()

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
    rate_limit._limiter.reset()


@pytest.fixture
def world(session_factory) -> dict:
    with session_factory() as database:
        password_hash = hash_password(PASSWORD)
        org = Organization(name="Lotus Court", slug="lotus-court", organization_type=OrganizationType.RESIDENTIAL, settings={"timezone": "UTC"})
        database.add(org)
        database.flush()
        a = Building(organization_id=org.id, name="Block A")
        b = Building(organization_id=org.id, name="Block B")
        database.add_all([a, b])
        database.flush()
        rooms = {
            "A101": Room(organization_id=org.id, name="A-101", room_type=RoomType.ACCOMMODATION, capacity=2, building_id=a.id),
            "A102": Room(organization_id=org.id, name="A-102", room_type=RoomType.ACCOMMODATION, capacity=2, building_id=a.id),
            "AGYM": Room(organization_id=org.id, name="A Gym", room_type=RoomType.GYM, building_id=a.id),
            "B201": Room(organization_id=org.id, name="B-201", room_type=RoomType.ACCOMMODATION, capacity=2, building_id=b.id),
        }
        database.add_all(rooms.values())
        database.flush()
        ids: dict = {"org": org.id, "A": a.id, "B": b.id, "rooms": {k: r.id for k, r in rooms.items()}}
        people = {
            "owner": MembershipRole.OWNER, "coadmin": MembershipRole.ORGANIZATION_ADMIN,
            "mgr": MembershipRole.MANAGER, "mgr_A": MembershipRole.MANAGER, "mgr_B": MembershipRole.MANAGER,
            "tech": MembershipRole.STAFF, "resident": MembershipRole.RESIDENT,
        }
        for key, role in people.items():
            user = User(email=f"{key}@join.test", full_name=f"Person {key}", password_hash=password_hash, is_active=True)
            database.add(user)
            database.flush()
            membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE)
            database.add(membership)
            database.flush()
            ids[key], ids[f"{key}_m"] = user.id, membership.id
        for key, building in (("mgr_A", a), ("mgr_B", b)):
            database.add(MembershipScope(organization_id=org.id, membership_id=ids[f"{key}_m"], kind=ScopeKind.BUILDING, building_id=building.id))
        hq = User(email="hq@harbour.test", full_name="HQ Person", password_hash=password_hash, is_active=True, is_platform_admin=True)
        outsider = User(email="outsider@join.test", full_name="Out Sider", password_hash=password_hash, is_active=True)
        database.add_all([hq, outsider])
        database.commit()
        ids["hq"], ids["outsider"] = hq.id, outsider.id
        return ids


def headers(user_id: int, **extra) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=10), **extra}, SECRET, algorithm=JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


def invite(client, world, who: str, body: dict):
    return client.post(f"{O}/{world['org']}/invitations", json=body, headers=headers(world[who]))


def accept_new(client, created: dict, name: str = "New Person") -> dict:
    token = created["invite_path"].rsplit("/", 1)[1]
    response = client.post("/api/v1/invitations/accept-new", json={"token": token, "full_name": name, "password": PASSWORD})
    assert response.status_code in (200, 201), response.text
    return response.json()


def membership_of(session_factory, org_id: int, email: str) -> OrganizationMembership:
    with session_factory() as database:
        return database.scalar(
            select(OrganizationMembership).join(User).where(OrganizationMembership.organization_id == org_id, User.email == email)
        )


def area_rows(session_factory, membership_id: int) -> set:
    with session_factory() as database:
        return {(r.kind, r.building_id) for r in database.scalars(select(MembershipScope).where(MembershipScope.membership_id == membership_id))}


# ============================================================ invites carry area, team, flat
def test_owner_invites_manager_for_one_building(client, world, session_factory) -> None:
    created = invite(client, world, "owner", {"email": "newmgr@join.test", "role": "MANAGER", "area": {"building_ids": [world["A"]]}})
    assert created.status_code == 201, created.text
    assert created.json()["invitation"]["area_label"] == "Block A"
    accept_new(client, created.json())
    membership = membership_of(session_factory, world["org"], "newmgr@join.test")
    assert area_rows(session_factory, membership.id) == {(ScopeKind.BUILDING, world["A"])}


def test_managers_cannot_invite_managers_even_with_an_area(client, world) -> None:
    response = invite(client, world, "mgr", {"email": "x@join.test", "role": "MANAGER", "area": {"building_ids": [world["A"]]}})
    assert response.status_code == 403


def test_block_manager_staff_invite_inherits_their_area(client, world, session_factory) -> None:
    created = invite(client, world, "mgr_A", {"email": "plumber@join.test", "role": "STAFF"})
    assert created.status_code == 201, created.text
    assert created.json()["invitation"]["area_label"] == "Block A"
    accept_new(client, created.json())
    membership = membership_of(session_factory, world["org"], "plumber@join.test")
    # Not "whole organization": an invite can't give more than the inviter has.
    assert area_rows(session_factory, membership.id) == {(ScopeKind.BUILDING, world["A"])}


def test_block_manager_cannot_give_another_block(client, world) -> None:
    response = invite(client, world, "mgr_A", {"email": "x@join.test", "role": "STAFF", "area": {"building_ids": [world["B"]]}})
    assert response.status_code == 403
    whole = invite(client, world, "mgr_A", {"email": "y@join.test", "role": "STAFF", "area": {"whole_organization": True}})
    assert whole.status_code == 403


def test_staff_invite_with_post_and_team(client, world, session_factory) -> None:
    team = client.post(f"{O}/{world['org']}/teams", json={"name": "Plumbing"}, headers=headers(world["owner"])).json()
    created = invite(client, world, "mgr", {"email": "ramu@join.test", "role": "STAFF", "position_key": "plumber", "team_id": team["id"]})
    if created.status_code == 403 and "position" in created.text.lower():  # template without a plumber post
        created = invite(client, world, "mgr", {"email": "ramu@join.test", "role": "STAFF", "team_id": team["id"]})
    assert created.status_code == 201, created.text
    assert created.json()["invitation"]["team_name"] == "Plumbing"
    accept_new(client, created.json())
    membership = membership_of(session_factory, world["org"], "ramu@join.test")
    with session_factory() as database:
        assert database.scalar(select(TeamMember.id).where(TeamMember.team_id == team["id"], TeamMember.membership_id == membership.id))


def test_extras_must_fit_the_role(client, world) -> None:
    team = client.post(f"{O}/{world['org']}/teams", json={"name": "Electrical"}, headers=headers(world["owner"])).json()
    cases = [
        {"email": "r1@join.test", "role": "RESIDENT", "area": {"building_ids": [world["A"]]}},
        {"email": "r2@join.test", "role": "RESIDENT", "team_id": team["id"]},
        {"email": "s1@join.test", "role": "STAFF", "room_id": world["rooms"]["A101"]},
        {"email": "s2@join.test", "role": "STAFF", "team_id": 99999},
        {"email": "s3@join.test", "role": "STAFF", "area": {"building_ids": [99999]}},
    ]
    for body in cases:
        assert invite(client, world, "owner", body).status_code == 422, body


def test_resident_invite_links_the_flat(client, world, session_factory) -> None:
    created = invite(client, world, "mgr_A", {"email": "ananya@join.test", "role": "RESIDENT", "full_name": "Ananya", "room_id": world["rooms"]["A101"]})
    assert created.status_code == 201, created.text
    summary = created.json()["invitation"]
    assert summary["room_label"] == "A-101 · Block A" and summary["full_name"] == "Ananya"
    accept_new(client, created.json(), "Ananya R")
    membership = membership_of(session_factory, world["org"], "ananya@join.test")
    assert membership.home_room_id == world["rooms"]["A101"]
    directory = client.get(f"{O}/{world['org']}/members/directory", params={"search": "ananya"}, headers=headers(world["owner"])).json()
    assert directory["items"][0]["home_label"] == "A-101 · Block A"


def test_block_manager_cannot_place_resident_in_another_block(client, world) -> None:
    response = invite(client, world, "mgr_A", {"email": "x@join.test", "role": "RESIDENT", "room_id": world["rooms"]["B201"]})
    assert response.status_code == 403


def test_resend_keeps_the_extras(client, world) -> None:
    created = invite(client, world, "mgr_A", {"email": "keep@join.test", "role": "RESIDENT", "room_id": world["rooms"]["A102"]}).json()
    resent = client.post(f"{O}/{world['org']}/invitations/{created['invitation']['id']}/resend", headers=headers(world["mgr_A"]))
    assert resent.status_code == 201, resent.text
    assert resent.json()["invitation"]["room_label"] == "A-102 · Block A"


# ============================================================ residents' flats
def test_setting_a_residents_flat(client, world) -> None:
    url = f"{O}/{world['org']}/members/{world['resident_m']}/home"
    assert client.put(url, json={"room_id": world["rooms"]["A101"]}, headers=headers(world["mgr_A"])).status_code == 200
    # Block B manager: the resident now lives outside their area.
    assert client.put(url, json={"room_id": world["rooms"]["B201"]}, headers=headers(world["mgr_B"])).status_code == 403
    assert client.put(url, json={"room_id": world["rooms"]["B201"]}, headers=headers(world["mgr_A"])).status_code == 403
    assert client.put(url, json={"room_id": None}, headers=headers(world["tech"])).status_code == 403
    moved = client.put(url, json={"room_id": world["rooms"]["B201"]}, headers=headers(world["owner"]))
    assert moved.status_code == 200 and moved.json()["home_label"] == "B-201 · Block B"
    not_resident = client.put(f"{O}/{world['org']}/members/{world['tech_m']}/home", json={"room_id": world["rooms"]["A101"]}, headers=headers(world["owner"]))
    assert not_resident.status_code == 422


def test_flat_options_follow_the_area(client, world) -> None:
    labels = {f["label"] for f in client.get(f"{O}/{world['org']}/flat-options", headers=headers(world["mgr_A"])).json()["items"]}
    assert labels == {"A-101 · Block A", "A-102 · Block A"}  # homes only, Block A only


# ============================================================ join codes
def make_code(client, world, who="mgr_A", building="A", **extra):
    body = {"building_id": world[building] if building else None, **extra}
    return client.post(f"{O}/{world['org']}/join-codes", json=body, headers=headers(world[who]))


def test_who_can_make_join_codes(client, world) -> None:
    assert make_code(client, world, "mgr_A", "A").status_code == 201
    assert make_code(client, world, "mgr_A", "B").status_code == 403
    assert make_code(client, world, "mgr_A", None).status_code == 403
    assert make_code(client, world, "owner", None).status_code == 201
    assert make_code(client, world, "tech", "A").status_code == 403
    assert make_code(client, world, "resident", "A").status_code == 403
    listed = client.get(f"{O}/{world['org']}/join-codes", headers=headers(world["mgr_A"])).json()["items"]
    assert len(listed) == 1 and listed[0]["building_name"] == "Block A"  # the org-wide code isn't theirs


def test_public_code_preview_lists_that_buildings_flats(client, world) -> None:
    code = make_code(client, world).json()["code"]
    preview = client.get(f"/api/v1/public/join/{code}")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["organization_name"] == "Lotus Court" and body["building_name"] == "Block A"
    assert {f["label"] for f in body["flats"]} == {"A-101 · Block A", "A-102 · Block A"}
    assert client.get(f"/api/v1/public/join/{code.lower().replace('-', '')}").status_code == 200  # forgiving input
    assert client.get("/api/v1/public/join/ZZZZ-ZZZZ").status_code == 404


def test_switched_off_or_expired_codes_stop_working(client, world, session_factory) -> None:
    created = make_code(client, world).json()
    off = client.patch(f"{O}/{world['org']}/join-codes/{created['id']}", json={"is_active": False}, headers=headers(world["mgr_A"]))
    assert off.status_code == 200
    assert client.get(f"/api/v1/public/join/{created['code']}").status_code == 404
    second = make_code(client, world).json()
    with session_factory() as database:
        row = database.get(JoinCode, second["id"])
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        database.commit()
    assert client.get(f"/api/v1/public/join/{second['code']}").status_code == 404
    # Block B's manager can't switch Block A's code.
    third = make_code(client, world).json()
    assert client.patch(f"{O}/{world['org']}/join-codes/{third['id']}", json={"is_active": False}, headers=headers(world["mgr_B"])).status_code == 404


def join_new(client, code: str, email: str, room_id: int | None):
    return client.post(
        f"/api/v1/public/join/{code}",
        json={"full_name": "Kiran", "email": email, "password": PASSWORD, "room_id": room_id},
    )


def test_join_code_request_waits_for_the_right_manager(client, world, session_factory) -> None:
    code = make_code(client, world).json()["code"]
    sent = join_new(client, code, "kiran@join.test", world["rooms"]["A102"])
    assert sent.status_code == 201, sent.text
    assert sent.json()["status"] == "PENDING"
    with session_factory() as database:
        kiran = database.scalar(select(User).where(User.email == "kiran@join.test"))
    # No access before approval.
    assert client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(kiran.id)).status_code == 404
    mine = client.get("/api/v1/me/join-requests", headers=headers(kiran.id)).json()["items"]
    assert mine[0]["status"] == "PENDING" and mine[0]["organization_name"] == "Lotus Court"
    # Block B's manager doesn't see it; Block A's does.
    assert client.get(f"{O}/{world['org']}/join-requests", headers=headers(world["mgr_B"])).json()["items"] == []
    pending = client.get(f"{O}/{world['org']}/join-requests", headers=headers(world["mgr_A"])).json()["items"]
    assert len(pending) == 1 and pending[0]["room_label"] == "A-102 · Block A"
    assert client.post(f"{O}/{world['org']}/join-requests/{pending[0]['id']}/approve", headers=headers(world["mgr_B"])).status_code == 404
    assert client.post(f"{O}/{world['org']}/join-requests/{pending[0]['id']}/approve", headers=headers(world["tech"])).status_code == 403
    approved = client.post(f"{O}/{world['org']}/join-requests/{pending[0]['id']}/approve", headers=headers(world["mgr_A"]))
    assert approved.status_code == 200, approved.text
    membership = membership_of(session_factory, world["org"], "kiran@join.test")
    assert membership.role == MembershipRole.RESIDENT and membership.home_room_id == world["rooms"]["A102"]
    assert client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(kiran.id)).status_code == 200
    again = client.post(f"{O}/{world['org']}/join-requests/{pending[0]['id']}/approve", headers=headers(world["mgr_A"]))
    assert again.status_code == 409


def test_join_code_rules(client, world) -> None:
    code = make_code(client, world).json()["code"]
    assert join_new(client, code, "flat@join.test", world["rooms"]["B201"]).status_code == 422  # not this building
    assert join_new(client, code, "flat@join.test", world["rooms"]["AGYM"]).status_code == 422  # not a home
    assert join_new(client, code, "owner@join.test", None).status_code == 409  # account exists: sign in first
    short = client.post(f"/api/v1/public/join/{code}", json={"full_name": "K", "email": "k@join.test", "password": "short"})
    assert short.status_code == 422
    # Existing account joins from inside the app; a second request is refused.
    first = client.post("/api/v1/me/join-requests", json={"code": code, "room_id": world["rooms"]["A101"]}, headers=headers(world["outsider"]))
    assert first.status_code == 201, first.text
    second = client.post("/api/v1/me/join-requests", json={"code": code}, headers=headers(world["outsider"]))
    assert second.status_code == 409
    member = client.post("/api/v1/me/join-requests", json={"code": code}, headers=headers(world["resident"]))
    assert member.status_code == 409
    # The person can withdraw; the manager can decline.
    request_id = first.json()["id"]
    assert client.post(f"/api/v1/me/join-requests/{request_id}/cancel", headers=headers(world["outsider"])).json()["status"] == "CANCELLED"
    again = client.post("/api/v1/me/join-requests", json={"code": code}, headers=headers(world["outsider"])).json()
    declined = client.post(f"{O}/{world['org']}/join-requests/{again['id']}/decline", headers=headers(world["owner"]))
    assert declined.status_code == 200 and declined.json()["status"] == "REJECTED"


def test_join_without_a_flat_only_reaches_whole_org_managers(client, world) -> None:
    code = make_code(client, world, "owner", None).json()["code"]
    assert join_new(client, code, "noflat@join.test", None).status_code == 201
    assert client.get(f"{O}/{world['org']}/join-requests", headers=headers(world["mgr_A"])).json()["items"] == []
    assert len(client.get(f"{O}/{world['org']}/join-requests", headers=headers(world["mgr"])).json()["items"]) == 1


# ============================================================ HQ door
@pytest.mark.hq_two_step
def test_hq_needs_the_hq_door_and_a_code(client, world, session_factory) -> None:
    # The normal door refuses HQ accounts.
    normal = client.post("/api/v1/auth/login", json={"email": "hq@harbour.test", "password": PASSWORD})
    assert normal.status_code == 403 and "/hq" in normal.json()["detail"]
    # A plain token (no second step) doesn't reach the console.
    assert client.get("/api/v1/platform/stats", headers=headers(world["hq"])).status_code == 403
    # Step 1: password → challenge + first-time setup.
    step1 = client.post("/api/v1/auth/hq/login", json={"email": "hq@harbour.test", "password": PASSWORD})
    assert step1.status_code == 200, step1.text
    body = step1.json()
    assert body["setup_required"] is True and body["secret"] and body["otpauth_uri"].startswith("otpauth://totp/")
    # The challenge is not an access token.
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['challenge']}"}).status_code == 401
    wrong = client.post("/api/v1/auth/hq/verify", json={"challenge": body["challenge"], "code": "000000"})
    assert wrong.status_code == 401
    code = totp.code_at(body["secret"], totp.current_step())
    step2 = client.post("/api/v1/auth/hq/verify", json={"challenge": body["challenge"], "code": code})
    assert step2.status_code == 200, step2.text
    token = step2.json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/platform/stats", headers=auth).status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth).json()["hq_session"] is True
    # Next sign-in: no setup, and the same code can't be used twice.
    again = client.post("/api/v1/auth/hq/login", json={"email": "hq@harbour.test", "password": PASSWORD}).json()
    assert again["setup_required"] is False and "secret" not in again
    replay = client.post("/api/v1/auth/hq/verify", json={"challenge": again["challenge"], "code": code})
    assert replay.status_code == 401
    with session_factory() as database:
        assert database.get(User, world["hq"]).totp_enabled_at is not None


@pytest.mark.hq_two_step
def test_hq_door_refuses_everyone_else(client, world) -> None:
    owner = client.post("/api/v1/auth/hq/login", json={"email": "owner@join.test", "password": PASSWORD})
    assert owner.status_code == 401
    wrong = client.post("/api/v1/auth/hq/login", json={"email": "hq@harbour.test", "password": "not-the-password"})
    assert wrong.status_code == 401
    assert client.post("/api/v1/auth/hq/verify", json={"challenge": "x" * 40, "code": "123456"}).status_code == 401
    # Tenant people still use the normal door.
    assert client.post("/api/v1/auth/login", json={"email": "owner@join.test", "password": PASSWORD}).status_code == 200
    # An HQ claim on a non-HQ account means nothing.
    assert client.get("/api/v1/platform/stats", headers=headers(world["owner"], hq=True)).status_code == 403


def test_totp_codes() -> None:
    # RFC 6238 test vector (SHA-1, secret "12345678901234567890", T=59 → 94287082 → last 6 digits).
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code_at(secret, 59 // 30) == "287082"
    assert totp.verify(secret, "287 082", now=59) == 1
    assert totp.verify(secret, "287082", now=59, last_step=1) is None
    assert totp.verify(secret, "12345", now=59) is None


# ============================================================ HQ plans
def test_hq_sets_plans_by_hand(client, world, session_factory) -> None:
    hq = headers(world["hq"])
    catalog = client.get("/api/v1/platform/plans", headers=hq).json()
    assert {p["key"] for p in catalog["plans"]} >= {"TRIAL", "STARTER", "GROWTH"}
    url = f"/api/v1/platform/organizations/{world['org']}/subscription"
    changed = client.patch(url, json={"plan": "GROWTH", "subscription_status": "ACTIVE"}, headers=hq)
    assert changed.status_code == 200, changed.text
    assert changed.json()["plan"] == "GROWTH" and changed.json()["subscription_status"] == "ACTIVE"
    assert client.patch(url, json={"plan": "GOLD"}, headers=hq).status_code == 422
    assert client.patch(url, json={"subscription_status": "SUSPENDED"}, headers=hq).status_code == 422
    with session_factory() as database:
        before = database.get(Organization, world["org"]).trial_ends_at
    extended = client.patch(url, json={"extend_trial_days": 7}, headers=hq)
    assert extended.status_code == 200
    with session_factory() as database:
        after = database.get(Organization, world["org"]).trial_ends_at
    assert after.replace(tzinfo=UTC) >= before.replace(tzinfo=UTC) + timedelta(days=7) - timedelta(seconds=5)
    assert client.patch(url, json={"plan": "STARTER"}, headers=headers(world["owner"])).status_code == 403


def test_new_workspaces_start_a_trial(world, session_factory) -> None:
    with session_factory() as database:
        org = database.get(Organization, world["org"])
        assert org.plan == "TRIAL" and org.trial_ends_at is not None


# ============================================================ public pages
def test_workspace_page(client, world) -> None:
    page = client.get("/api/v1/public/workspaces/lotus-court")
    assert page.status_code == 200 and page.json() == {"name": "Lotus Court", "slug": "lotus-court", "organization_type": "RESIDENTIAL"}
    assert client.get("/api/v1/public/workspaces/nope").status_code == 404


def test_qr_report_ticket_tracking(client, world, monkeypatch) -> None:
    payloads: list[str] = []
    monkeypatch.setattr(qr_codes, "_qr_png", lambda p: payloads.append(p) or b"\x89PNG\r\n\x1a\n")
    created = client.post(f"{O}/{world['org']}/qr-codes", json={"target_type": "ROOM", "target_id": world["rooms"]["AGYM"]}, headers=headers(world["mgr"]))
    assert created.status_code == 201, created.text
    token = payloads[0].rsplit("/", 1)[1]
    assert created.json()["public_url"].endswith(f"/qr/{token}")  # shown once, on creation
    listed = client.get(f"{O}/{world['org']}/qr-codes", headers=headers(world["mgr"])).json()["items"]
    assert all(item.get("public_url") is None for item in listed)  # never again
    report = client.post(
        f"/api/v1/public/qr/{token}/reports",
        data={"reporter_name": "Visitor", "reporter_contact": "9999999999", "title": "Treadmill broken", "description": "Belt slips", "category": "GENERAL"},
    )
    assert report.status_code == 201, report.text
    ticket = report.json()["ticket"]
    assert ticket and len(ticket) == 11
    tracked = client.get(f"/api/v1/public/track/{ticket}")
    assert tracked.status_code == 200, tracked.text
    body = tracked.json()
    assert body["title"] == "Treadmill broken" and body["status"] == "OPEN" and body["location_label"] == "A Gym"
    assert "Visitor" not in str(body) and "9999999999" not in str(body)
    assert client.get(f"/api/v1/public/track/{ticket.lower()}").status_code == 200
    assert client.get("/api/v1/public/track/HR-00001").status_code == 404


def test_residents_see_their_flat_and_room_names(client, world) -> None:
    client.put(f"{O}/{world['org']}/members/{world['resident_m']}/home", json={"room_id": world["rooms"]["A101"]}, headers=headers(world["owner"]))
    mine = client.get(f"{O}/me", headers=headers(world["resident"])).json()
    assert mine[0]["home_room_id"] == world["rooms"]["A101"] and mine[0]["home_label"] == "A-101 · Block A"
    created = client.post(
        f"{O}/{world['org']}/maintenance-requests",
        json={"title": "Tap leaking", "description": "Kitchen", "category": "PLUMBING", "priority": "MEDIUM", "room_id": world["rooms"]["A101"]},
        headers=headers(world["resident"]),
    )
    assert created.status_code == 201, created.text
    assert created.json()["room_name"] == "A-101"
    listed = client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(world["resident"])).json()
    assert listed["items"][0]["room_name"] == "A-101"
    # Block A's manager now sees it; Block B's doesn't (the flat places it).
    assert any(r["id"] == created.json()["id"] for r in client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(world["mgr_A"])).json()["items"])
    assert not any(r["id"] == created.json()["id"] for r in client.get(f"{O}/{world['org']}/maintenance-requests", headers=headers(world["mgr_B"])).json()["items"])


# ============================================================ invitation emails
def test_invite_reports_whether_the_email_went_out(client, world, monkeypatch) -> None:
    import smtplib

    body = {"email": "mail1@join.test", "role": "RESIDENT"}
    none = invite(client, world, "owner", body).json()
    assert none["email_delivery"] == "NOT_CONFIGURED" and "isn't set up" in none["notice"]

    sent: list = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            sent.append((host, port))
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def starttls(self):
            pass
        def login(self, user, password):
            pass
        def send_message(self, msg):
            sent.append(msg["To"])

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    ok = invite(client, world, "owner", {"email": "mail2@join.test", "role": "RESIDENT"}).json()
    assert ok["email_delivery"] == "SENT" and "mail2@join.test" in sent

    class BrokenSMTP(FakeSMTP):
        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"bad app password")

    monkeypatch.setattr(settings, "smtp_username", "me@example.test")
    monkeypatch.setattr(settings, "smtp_password", "wrong")
    monkeypatch.setattr(smtplib, "SMTP", BrokenSMTP)
    failed = invite(client, world, "owner", {"email": "mail3@join.test", "role": "RESIDENT"})
    assert failed.status_code == 201  # the invite still exists; only the email failed
    assert failed.json()["email_delivery"] == "FAILED"


def test_hq_two_step_can_be_switched_off_for_local_demos(client, world, monkeypatch) -> None:
    monkeypatch.setattr(settings, "hq_two_factor_required", False)
    step = client.post("/api/v1/auth/hq/login", json={"email": "hq@harbour.test", "password": PASSWORD})
    assert step.status_code == 200, step.text
    body = step.json()
    assert body["two_step"] is False and "challenge" not in body
    auth = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=auth).json()["hq_session"] is True
    assert client.get("/api/v1/platform/stats", headers=auth).status_code == 200
    # Still only HQ accounts.
    assert client.post("/api/v1/auth/hq/login", json={"email": "owner@join.test", "password": PASSWORD}).status_code == 401
