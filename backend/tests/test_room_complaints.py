"""WP2 Tests: Room On-Call, Multi-Issue Complaints, and Issue Resolution.

Run with:
    backend\\.venv\\Scripts\\python -m pytest -o pythonpath=backend backend/tests/test_room_complaints.py -v
"""
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.enums import (
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    Priority,
    RequestStatus,
    RoomType,
)
from app.db.models import (
    Building,
    Floor,
    MaintenanceIssue,
    MaintenanceRequest,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "wp2-room-complaints-test-secret-at-least-32-chars"


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'wp2.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    monkeypatch.setattr(settings, "environment", "development")
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "storage_dir", storage_dir)

    def override() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


# ── Fixtures & Setup Helpers ──────────────────────────────────────────────────

def _create_user(sf: sessionmaker, email: str, name: str = "Test User") -> User:
    with sf() as db:
        user = User(
            email=email,
            password_hash=hash_password("Password123!"),
            full_name=name,
            is_active=True,
            token_version=1,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def _create_org(sf: sessionmaker, slug: str = "wp2-org") -> Organization:
    with sf() as db:
        org = Organization(
            name="WP2 Org",
            slug=slug,
            organization_type=OrganizationType.RESIDENTIAL,
        )
        db.add(org)
        db.commit()
        db.refresh(org)
        return org


def _join(sf: sessionmaker, user_id: int, org_id: int, role: MembershipRole) -> OrganizationMembership:
    with sf() as db:
        mem = OrganizationMembership(
            organization_id=org_id,
            user_id=user_id,
            role=role,
            status=MembershipStatus.ACTIVE,
        )
        db.add(mem)
        db.commit()
        db.refresh(mem)
        return mem


def _login(client: TestClient, email: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_hierarchy(sf: sessionmaker, org_id: int) -> Room:
    with sf() as db:
        b = Building(organization_id=org_id, name="Tower Alpha", code="T-A")
        db.add(b)
        db.flush()
        f = Floor(organization_id=org_id, building_id=b.id, floor_number=3, floor_label="3rd Floor")
        db.add(f)
        db.flush()
        room = Room(
            organization_id=org_id,
            building_id=b.id,
            floor_id=f.id,
            name="Room 305",
            room_type=RoomType.ACCOMMODATION,
            capacity=2,
            amenities=["WiFi", "Air Conditioning"],
        )
        db.add(room)
        db.commit()
        db.refresh(room)
        return room


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestMultiIssueComplaints:
    def test_report_complaint_with_single_issue(self, client, session_factory):
        org = _create_org(session_factory, "single-issue-org")
        mgr = _create_user(session_factory, "mgr@example.com", "Manager Bob")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        room = _create_hierarchy(session_factory, org.id)
        token = _login(client, "mgr@example.com")

        payload = {
            "title": "Broken window lock",
            "description": "Window in room 305 cannot be locked properly",
            "category": "MAINTENANCE",
            "priority": "HIGH",
            "room_id": room.id,
            "issues": [
                {
                    "title": "Latch mechanism stuck",
                    "description": "The metal latch is jammed with paint",
                    "category": "CARPENTRY",
                    "priority": "HIGH",
                }
            ],
        }
        resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json=payload,
            headers=_auth(token),
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["title"] == "Broken window lock"
        assert data["issue_count"] == 1
        assert len(data["issues"]) == 1
        assert data["issues"][0]["title"] == "Latch mechanism stuck"
        assert data["issues"][0]["status"] == "OPEN"

    def test_report_complaint_with_multiple_issues(self, client, session_factory):
        org = _create_org(session_factory, "multi-issue-org")
        mgr = _create_user(session_factory, "mgr2@example.com", "Manager Jane")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        room = _create_hierarchy(session_factory, org.id)
        token = _login(client, "mgr2@example.com")

        payload = {
            "title": "Room 305 comprehensive maintenance",
            "description": "Multiple problems noticed after tenant checkout",
            "category": "GENERAL",
            "priority": "MEDIUM",
            "room_id": room.id,
            "issues": [
                {"title": "Ceiling light flickering", "description": "Needs new bulb", "category": "ELECTRICAL", "priority": "LOW"},
                {"title": "Water tap leaking", "description": "Constant drip in washroom", "category": "PLUMBING", "priority": "MEDIUM"},
                {"title": "Door lock damaged", "description": "Key gets jammed", "category": "CARPENTRY", "priority": "URGENT"},
            ],
        }
        resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json=payload,
            headers=_auth(token),
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["issue_count"] == 3
        assert data["resolved_issue_count"] == 0
        assert len(data["issues"]) == 3
        titles = {i["title"] for i in data["issues"]}
        assert "Ceiling light flickering" in titles
        assert "Water tap leaking" in titles
        assert "Door lock damaged" in titles

    def test_validation_rejects_empty_issue_fields(self, client, session_factory):
        org = _create_org(session_factory, "valid-org")
        mgr = _create_user(session_factory, "mgr3@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        room = _create_hierarchy(session_factory, org.id)
        token = _login(client, "mgr3@example.com")

        payload = {
            "title": "Valid title",
            "description": "Valid description",
            "category": "GENERAL",
            "room_id": room.id,
            "issues": [
                {"title": "   ", "description": "Missing title", "category": "PLUMBING"},
            ],
        }
        resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json=payload,
            headers=_auth(token),
        )
        assert resp.status_code == 422


class TestIssueResolutionWorkflow:
    def test_resolve_one_issue_while_others_remain_open(self, client, session_factory):
        org = _create_org(session_factory, "resolve-partial-org")
        mgr = _create_user(session_factory, "mgr_p@example.com")
        staff = _create_user(session_factory, "staff_p@example.com", "Technician Tim")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        staff_mem = _join(session_factory, staff.id, org.id, MembershipRole.STAFF)
        room = _create_hierarchy(session_factory, org.id)

        mgr_token = _login(client, "mgr_p@example.com")
        staff_token = _login(client, "staff_p@example.com")

        # 1. Create request with 2 issues
        req = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json={
                "title": "Kitchen issues",
                "description": "Kitchen tap and light problem",
                "category": "GENERAL",
                "room_id": room.id,
                "issues": [
                    {"title": "Light bulb", "description": "Replace bulb", "category": "ELECTRICAL"},
                    {"title": "Tap leak", "description": "Fix pipe", "category": "PLUMBING"},
                ],
            },
            headers=_auth(mgr_token),
        ).json()

        req_id = req["id"]
        issue1_id = req["issues"][0]["id"]
        issue2_id = req["issues"][1]["id"]

        # 2. Assign to staff and mark IN_PROGRESS
        client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/assignments",
            json={"staff_membership_id": staff_mem.id},
            headers=_auth(mgr_token),
        )
        client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/start",
            headers=_auth(staff_token),
        )

        # 3. Staff resolves issue 1 only
        res_resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/issues/{issue1_id}/resolve",
            json={"resolution_notes": "Replaced bulb with 12W LED"},
            headers=_auth(staff_token),
        )
        assert res_resp.status_code == 200
        assert res_resp.json()["status"] == "COMPLETED"
        assert res_resp.json()["resolution_notes"] == "Replaced bulb with 12W LED"

        # 4. Verify request status: main request MUST STILL BE IN_PROGRESS (issue 2 is still open)
        check_req = client.get(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}",
            headers=_auth(mgr_token),
        ).json()
        assert check_req["status"] == "IN_PROGRESS"
        assert check_req["resolved_issue_count"] == 1
        assert check_req["issue_count"] == 2

        # 5. Resolve issue 2 -> Now all issues are resolved -> Parent completes!
        res_resp2 = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/issues/{issue2_id}/resolve",
            json={"resolution_notes": "Replaced washer in tap"},
            headers=_auth(staff_token),
        )
        assert res_resp2.status_code == 200

        check_req2 = client.get(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}",
            headers=_auth(mgr_token),
        ).json()
        assert check_req2["status"] == "COMPLETED"
        assert check_req2["resolved_issue_count"] == 2

    def test_resident_cannot_resolve_issues(self, client, session_factory):
        org = _create_org(session_factory, "res-forbidden-org")
        mgr = _create_user(session_factory, "mgr_rf@example.com")
        res = _create_user(session_factory, "res_rf@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        _join(session_factory, res.id, org.id, MembershipRole.RESIDENT)
        room = _create_hierarchy(session_factory, org.id)

        mgr_token = _login(client, "mgr_rf@example.com")
        res_token = _login(client, "res_rf@example.com")

        req = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json={
                "title": "Door squeak",
                "description": "Oil the hinges",
                "category": "GENERAL",
                "room_id": room.id,
                "issues": [{"title": "Hinges", "description": "Need oil", "category": "GENERAL"}],
            },
            headers=_auth(mgr_token),
        ).json()

        issue_id = req["issues"][0]["id"]

        resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req['id']}/issues/{issue_id}/resolve",
            headers=_auth(res_token),
        )
        assert resp.status_code == 403

    def test_reopen_issue_reopens_request(self, client, session_factory):
        org = _create_org(session_factory, "reopen-org")
        mgr = _create_user(session_factory, "mgr_ro@example.com")
        staff = _create_user(session_factory, "staff_ro@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        staff_mem = _join(session_factory, staff.id, org.id, MembershipRole.STAFF)
        room = _create_hierarchy(session_factory, org.id)

        mgr_token = _login(client, "mgr_ro@example.com")
        staff_token = _login(client, "staff_ro@example.com")

        # Create, assign, start, and resolve
        req = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json={
                "title": "Sink clogged",
                "description": "Water backing up",
                "category": "PLUMBING",
                "room_id": room.id,
                "issues": [{"title": "Drain pipe", "description": "Unclog drain", "category": "PLUMBING"}],
            },
            headers=_auth(mgr_token),
        ).json()

        req_id = req["id"]
        issue_id = req["issues"][0]["id"]

        client.post(f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/assignments", json={"staff_membership_id": staff_mem.id}, headers=_auth(mgr_token))
        client.post(f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/start", headers=_auth(staff_token))
        client.post(f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/issues/{issue_id}/resolve", headers=_auth(staff_token))

        # Request is now COMPLETED
        check = client.get(f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}", headers=_auth(mgr_token)).json()
        assert check["status"] == "COMPLETED"

        # Manager reopens the issue
        reopen_resp = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}/issues/{issue_id}/reopen",
            json={"note": "Sink still draining slowly"},
            headers=_auth(mgr_token),
        )
        assert reopen_resp.status_code == 200
        assert reopen_resp.json()["status"] == "IN_PROGRESS"

        # Parent request is reopened to IN_PROGRESS
        check2 = client.get(f"/api/v1/organizations/{org.id}/maintenance-requests/{req_id}", headers=_auth(mgr_token)).json()
        assert check2["status"] == "IN_PROGRESS"


class TestRoomOnCallView:
    def test_get_room_on_call_with_hierarchy_and_history(self, client, session_factory):
        org = _create_org(session_factory, "oncall-org")
        mgr = _create_user(session_factory, "mgr_oc@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        room = _create_hierarchy(session_factory, org.id)
        token = _login(client, "mgr_oc@example.com")

        # Create one open complaint and one completed complaint
        client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json={
                "title": "Open faucet drip",
                "description": "Currently dripping",
                "category": "PLUMBING",
                "room_id": room.id,
            },
            headers=_auth(token),
        )

        completed_req = client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests",
            json={
                "title": "Old carpet stain",
                "description": "Cleaned last week",
                "category": "HOUSEKEEPING",
                "room_id": room.id,
            },
            headers=_auth(token),
        ).json()

        # Cancel/complete the second request
        client.post(
            f"/api/v1/organizations/{org.id}/maintenance-requests/{completed_req['id']}/cancel",
            json={"note": "Already taken care of"},
            headers=_auth(token),
        )

        # Fetch room on-call view
        resp = client.get(
            f"/api/v1/organizations/{org.id}/rooms/{room.id}/on-call",
            headers=_auth(token),
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["name"] == "Room 305"
        assert "Tower Alpha → 3rd Floor → Room 305" in data["hierarchy"]["path"]
        assert len(data["open_complaints"]) == 1
        assert data["open_complaints"][0]["title"] == "Open faucet drip"
        assert len(data["complaint_history"]) == 1
        assert data["complaint_history"][0]["title"] == "Old carpet stain"

    def test_cross_org_room_access_denied(self, client, session_factory):
        with session_factory() as db:
            org1 = Organization(name="Org 1", slug="org1-oc", organization_type=OrganizationType.RESIDENTIAL)
            org2 = Organization(name="Org 2", slug="org2-oc", organization_type=OrganizationType.RESIDENTIAL)
            db.add_all([org1, org2])
            db.commit()
            db.refresh(org1)
            db.refresh(org2)

        user1 = _create_user(session_factory, "u1@example.com")
        _join(session_factory, user1.id, org1.id, MembershipRole.MANAGER)
        room2 = _create_hierarchy(session_factory, org2.id)

        token1 = _login(client, "u1@example.com")

        # User in Org 1 tries to access Room 2 in Org 2
        resp = client.get(
            f"/api/v1/organizations/{org2.id}/rooms/{room2.id}/on-call",
            headers=_auth(token1),
        )
        assert resp.status_code in {403, 404}
