"""WP1 Building Hierarchy Tests.

Run with:
    backend\\.venv\\Scripts\\python -m pytest -o pythonpath=backend backend/tests/test_buildings.py -v
(requires BypassSandbox=true due to TestClient socket usage)
"""
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType, RoomType
from app.db.models import (
    Block,
    Building,
    Floor,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "buildings-test-secret-at-least-32-bytes-long"


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'buildings.db'}")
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


# ── Helpers ────────────────────────────────────────────────────────────────────

def _create_user(sf: sessionmaker, email: str, is_admin: bool = False) -> User:
    with sf() as db:
        user = User(
            email=email,
            password_hash=hash_password("Password123!"),
            full_name="Test User",
            is_active=True,
            token_version=1,
            is_platform_admin=is_admin,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def _create_org(sf: sessionmaker) -> Organization:
    with sf() as db:
        org = Organization(
            name="Test Org",
            slug="test-org",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        db.add(org)
        db.commit()
        db.refresh(org)
        return org


def _join(sf: sessionmaker, user_id: int, org_id: int, role: MembershipRole) -> None:
    with sf() as db:
        db.add(
            OrganizationMembership(
                organization_id=org_id,
                user_id=user_id,
                role=role,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.commit()


def _login(client: TestClient, email: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ── Tests: Buildings ───────────────────────────────────────────────────────────

class TestBuildingCRUD:
    def test_manager_creates_building(self, client, session_factory):
        org = _create_org(session_factory)
        mgr = _create_user(session_factory, "mgr@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, "mgr@example.com")

        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Main Building", "code": "MB", "address": "123 Main St"},
            headers=_auth(token),
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["name"] == "Main Building"
        assert data["code"] == "MB"
        assert data["organization_id"] == org.id

    def test_resident_cannot_create_building(self, client, session_factory):
        org = _create_org(session_factory)
        res = _create_user(session_factory, "res@example.com")
        _join(session_factory, res.id, org.id, MembershipRole.RESIDENT)
        token = _login(client, "res@example.com")

        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Sneaky Building"},
            headers=_auth(token),
        )
        assert resp.status_code == 403

    def test_staff_cannot_create_building(self, client, session_factory):
        org = _create_org(session_factory)
        staff = _create_user(session_factory, "staff@example.com")
        _join(session_factory, staff.id, org.id, MembershipRole.STAFF)
        token = _login(client, "staff@example.com")

        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Sneaky Building"},
            headers=_auth(token),
        )
        assert resp.status_code == 403

    def test_list_buildings_any_member(self, client, session_factory):
        org = _create_org(session_factory)
        mgr = _create_user(session_factory, "mgr2@example.com")
        res = _create_user(session_factory, "res2@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        _join(session_factory, res.id, org.id, MembershipRole.RESIDENT)

        mgr_token = _login(client, "mgr2@example.com")
        # Create building as manager
        client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Block A"},
            headers=_auth(mgr_token),
        )

        res_token = _login(client, "res2@example.com")
        resp = client.get(
            f"/api/v1/organizations/{org.id}/buildings",
            headers=_auth(res_token),
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_update_building(self, client, session_factory):
        org = _create_org(session_factory)
        mgr = _create_user(session_factory, "mgr3@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, "mgr3@example.com")

        create_resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Old Name"},
            headers=_auth(token),
        )
        bid = create_resp.json()["id"]

        patch_resp = client.patch(
            f"/api/v1/organizations/{org.id}/buildings/{bid}",
            json={"name": "New Name", "is_active": False},
            headers=_auth(token),
        )
        assert patch_resp.status_code == 200
        data = patch_resp.json()
        assert data["name"] == "New Name"
        assert data["is_active"] is False

    def test_duplicate_code_rejected(self, client, session_factory):
        org = _create_org(session_factory)
        mgr = _create_user(session_factory, "mgr4@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, "mgr4@example.com")

        client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Building One", "code": "B1"},
            headers=_auth(token),
        )
        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Building Two", "code": "B1"},  # same code
            headers=_auth(token),
        )
        assert resp.status_code == 409

    def test_cross_org_access_rejected(self, client, session_factory):
        """User in org A cannot access buildings from org B."""
        with session_factory() as db:
            org_a = Organization(name="Org A", slug="org-a", organization_type=OrganizationType.RESIDENTIAL)
            org_b = Organization(name="Org B", slug="org-b", organization_type=OrganizationType.HOSTEL)
            db.add_all([org_a, org_b])
            db.commit()
            db.refresh(org_a)
            db.refresh(org_b)

        user_a = _create_user(session_factory, "user-a@example.com")
        user_b = _create_user(session_factory, "user-b@example.com")
        _join(session_factory, user_a.id, org_a.id, MembershipRole.MANAGER)
        _join(session_factory, user_b.id, org_b.id, MembershipRole.MANAGER)

        # User B creates a building in org B
        token_b = _login(client, "user-b@example.com")
        resp = client.post(
            f"/api/v1/organizations/{org_b.id}/buildings",
            json={"name": "Secret Building"},
            headers=_auth(token_b),
        )
        assert resp.status_code == 201
        b_building_id = resp.json()["id"]

        # User A tries to access org B's building → 404
        token_a = _login(client, "user-a@example.com")
        resp = client.get(
            f"/api/v1/organizations/{org_b.id}/buildings/{b_building_id}",
            headers=_auth(token_a),
        )
        assert resp.status_code in (403, 404)

    def test_unauthenticated_request_rejected(self, client, session_factory):
        org = _create_org(session_factory)
        resp = client.get(f"/api/v1/organizations/{org.id}/buildings")
        assert resp.status_code == 401


# ── Tests: Blocks ──────────────────────────────────────────────────────────────

class TestBlockCRUD:
    def _setup(self, client, session_factory, email_suffix=""):
        org = _create_org(session_factory)
        # Give org a unique slug
        with session_factory() as db:
            o = db.get(Organization, org.id)
            o.slug = f"blk-org-{email_suffix}"
            db.commit()
        mgr = _create_user(session_factory, f"blk-mgr{email_suffix}@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, f"blk-mgr{email_suffix}@example.com")
        build_resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Main"},
            headers=_auth(token),
        )
        return org, token, build_resp.json()["id"]

    def test_create_block(self, client, session_factory):
        org, token, building_id = self._setup(client, session_factory, "1")
        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{building_id}/blocks",
            json={"name": "Block A", "code": "BLA"},
            headers=_auth(token),
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Block A"
        assert data["building_id"] == building_id

    def test_duplicate_block_code_rejected(self, client, session_factory):
        org, token, building_id = self._setup(client, session_factory, "2")
        client.post(
            f"/api/v1/organizations/{org.id}/buildings/{building_id}/blocks",
            json={"name": "Block X", "code": "X"},
            headers=_auth(token),
        )
        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{building_id}/blocks",
            json={"name": "Block Y", "code": "X"},
            headers=_auth(token),
        )
        assert resp.status_code == 409

    def test_wrong_building_returns_404(self, client, session_factory):
        org, token, _ = self._setup(client, session_factory, "3")
        resp = client.get(
            f"/api/v1/organizations/{org.id}/buildings/99999/blocks",
            headers=_auth(token),
        )
        assert resp.status_code == 404


# ── Tests: Floors ──────────────────────────────────────────────────────────────

class TestFloorCRUD:
    def _setup(self, client, session_factory, email_suffix=""):
        org = _create_org(session_factory)
        with session_factory() as db:
            o = db.get(Organization, org.id)
            o.slug = f"fl-org-{email_suffix}"
            db.commit()
        mgr = _create_user(session_factory, f"fl-mgr{email_suffix}@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, f"fl-mgr{email_suffix}@example.com")
        b_resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "Main"},
            headers=_auth(token),
        )
        return org, token, b_resp.json()["id"]

    def test_create_floor(self, client, session_factory):
        org, token, bid = self._setup(client, session_factory, "f1")
        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{bid}/floors",
            json={"floor_number": 1, "floor_label": "Ground Floor"},
            headers=_auth(token),
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["floor_number"] == 1
        assert data["floor_label"] == "Ground Floor"

    def test_duplicate_floor_number_rejected(self, client, session_factory):
        org, token, bid = self._setup(client, session_factory, "f2")
        client.post(
            f"/api/v1/organizations/{org.id}/buildings/{bid}/floors",
            json={"floor_number": 2},
            headers=_auth(token),
        )
        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{bid}/floors",
            json={"floor_number": 2},
            headers=_auth(token),
        )
        assert resp.status_code == 409

    def test_create_floor_with_block(self, client, session_factory):
        org, token, bid = self._setup(client, session_factory, "f3")
        blk_resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{bid}/blocks",
            json={"name": "Block A"},
            headers=_auth(token),
        )
        blk_id = blk_resp.json()["id"]

        resp = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{bid}/floors",
            json={"floor_number": 1, "block_id": blk_id},
            headers=_auth(token),
        )
        assert resp.status_code == 201
        assert resp.json()["block_id"] == blk_id


# ── Tests: Building Tree ───────────────────────────────────────────────────────

class TestBuildingTree:
    def test_tree_structure(self, client, session_factory):
        org = _create_org(session_factory)
        with session_factory() as db:
            o = db.get(Organization, org.id)
            o.slug = "tree-org"
            db.commit()
        mgr = _create_user(session_factory, "tree-mgr@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)
        token = _login(client, "tree-mgr@example.com")

        # Create building
        b = client.post(
            f"/api/v1/organizations/{org.id}/buildings",
            json={"name": "HQ"},
            headers=_auth(token),
        ).json()

        # Create block
        blk = client.post(
            f"/api/v1/organizations/{org.id}/buildings/{b['id']}/blocks",
            json={"name": "Wing A"},
            headers=_auth(token),
        ).json()

        # Create floor under block
        client.post(
            f"/api/v1/organizations/{org.id}/buildings/{b['id']}/floors",
            json={"floor_number": 1, "block_id": blk["id"]},
            headers=_auth(token),
        )

        resp = client.get(
            f"/api/v1/organizations/{org.id}/buildings/{b['id']}/tree",
            headers=_auth(token),
        )
        assert resp.status_code == 200
        tree = resp.json()
        assert tree["building"]["name"] == "HQ"
        assert len(tree["blocks"]) == 1
        assert tree["blocks"][0]["block"]["name"] == "Wing A"
        assert len(tree["blocks"][0]["floors"]) == 1
        assert tree["blocks"][0]["floors"][0]["floor"]["floor_number"] == 1


# ── Tests: Room hierarchy preservation ────────────────────────────────────────

class TestRoomHierarchyPreservation:
    """Existing room bookings and maintenance records must survive WP1 migration."""

    def test_existing_room_still_readable(self, client, session_factory):
        """Rooms without hierarchy data continue to work normally."""
        org = _create_org(session_factory)
        with session_factory() as db:
            o = db.get(Organization, org.id)
            o.slug = "preserve-org"
            db.commit()
        mgr = _create_user(session_factory, "preserve-mgr@example.com")
        _join(session_factory, mgr.id, org.id, MembershipRole.MANAGER)

        with session_factory() as db:
            room = Room(
                organization_id=org.id,
                name="Old Room",
                room_type=RoomType.COMMON,
                amenities=[],
            )
            db.add(room)
            db.commit()
            db.refresh(room)
            room_id = room.id

        # Verify room still exists and hierarchy columns are null
        with session_factory() as db:
            r = db.get(Room, room_id)
            assert r is not None
            assert r.building_id is None
            assert r.block_id is None
            assert r.floor_id is None

