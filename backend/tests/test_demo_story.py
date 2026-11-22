"""The Green Valley demo story, as automatic checks.

Each test builds the demo society from scripts/seed_green_valley.py on an empty
database and plays one scene of the demo guide. The test names read as the
rules Harbour must follow, so the list of results doubles as a summary:

    pytest tests/test_demo_story.py -v
"""
import importlib.util
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core import rate_limit
from app.core.config import settings
from app.core.security import JWT_ALGORITHM
from app.db.base import Base
from app.db.models import Organization, User
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "green-valley-story-tests-secret-with-32-bytes-or-more"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_green_valley.py"
spec = importlib.util.spec_from_file_location("seed_green_valley", SCRIPT)
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)

PASSWORD = seed.PASSWORD


@pytest.fixture
def demo(tmp_path, monkeypatch) -> Iterator[dict]:
    engine = build_engine(f"sqlite:///{tmp_path / 'green_valley.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    monkeypatch.setattr(seed, "SessionLocal", factory)
    rate_limit._limiter.reset()

    def override() -> Iterator[Session]:
        database = factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override
    try:
        gv_id, hostel_id = seed.create_people()
        with TestClient(app) as client:
            info = seed.seed_green_valley(seed.Api(client, gv_id))
            seed.seed_hostel(client, hostel_id)
            with factory() as database:
                ids = {u.email: u.id for u in database.scalars(select(User))}
            yield {"client": client, "org": gv_id, "hostel": hostel_id, "users": ids, "info": info, "db": factory}
    finally:
        app.dependency_overrides.clear()
        rate_limit._limiter.reset()
        engine.dispose()


def as_(demo, email: str, **claims) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(demo["users"][email]), "iat": now, "exp": now + timedelta(minutes=10), **claims}, SECRET, algorithm=JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


def requests_seen_by(demo, email: str) -> dict[str, dict]:
    url = f"/api/v1/organizations/{demo['org']}/maintenance-requests"
    items = demo["client"].get(url, params={"limit": 100}, headers=as_(demo, email)).json()["items"]
    return {item["title"]: item for item in items}


def flat_id(demo, name: str) -> int:
    rooms = demo["client"].get(f"/api/v1/organizations/{demo['org']}/flat-options", headers=as_(demo, seed.OWNER)).json()["items"]
    return next(r["id"] for r in rooms if r["label"].startswith(name))


def test_1_resident_reports_a_leak_and_it_goes_straight_to_the_plumber(demo) -> None:
    client, org = demo["client"], demo["org"]
    created = client.post(
        f"/api/v1/organizations/{org}/maintenance-requests",
        json={"title": "Shower drain blocked", "description": "Water collects in the shower.", "category": "PLUMBING", "room_id": flat_id(demo, "A-101")},
        headers=as_(demo, seed.ANANYA),
    )
    assert created.status_code == 201, created.text
    assert created.json()["team_name"] == "Plumbing"
    detail = client.get(f"/api/v1/organizations/{org}/maintenance-requests/{created.json()['id']}", headers=as_(demo, seed.MGR_A)).json()
    assert detail["status"] == "ASSIGNED"
    assert detail["current_assignment"]["staff_name"] == "Ramesh Yadav"


def test_2_plumber_finishes_the_job_and_the_resident_sees_it_fixed(demo) -> None:
    client, org = demo["client"], demo["org"]
    tap = requests_seen_by(demo, seed.PLUMBER)["Bathroom tap leaking"]
    assert client.post(f"/api/v1/organizations/{org}/maintenance-requests/{tap['id']}/complete", headers=as_(demo, seed.PLUMBER)).status_code == 200
    assert requests_seen_by(demo, seed.ANANYA)["Bathroom tap leaking"]["status"] == "COMPLETED"


def test_3_each_manager_sees_only_their_own_tower(demo) -> None:
    tower_a = requests_seen_by(demo, seed.MGR_A)
    tower_b = requests_seen_by(demo, seed.MGR_B)
    assert "Bathroom tap leaking" in tower_a and "Bathroom tap leaking" not in tower_b
    assert "Bedroom light flickering" in tower_b and "Bedroom light flickering" not in tower_a
    assert "Clubhouse gate light not working" in tower_a  # Priya also runs the common areas
    assert "Clubhouse gate light not working" not in tower_b
    everything = requests_seen_by(demo, seed.OWNER)
    assert {"Bathroom tap leaking", "Bedroom light flickering", "Clubhouse gate light not working"} <= set(everything)


def test_4_residents_see_only_their_own_requests(demo) -> None:
    assert set(requests_seen_by(demo, seed.KABIR)) == {"Bedroom light flickering", "Main door handle loose"}
    assert "Bedroom light flickering" not in requests_seen_by(demo, seed.ANANYA)


def test_5_a_new_resident_joins_with_a_code_and_waits_for_the_right_manager(demo) -> None:
    client, org = demo["client"], demo["org"]
    meera = as_(demo, "new.resident@greenvalley.test")
    assert client.get(f"/api/v1/organizations/{org}/maintenance-requests", headers=meera).status_code == 404  # no access yet
    assert client.get(f"/api/v1/organizations/{org}/join-requests", headers=as_(demo, seed.MGR_B)).json()["items"] == []
    waiting = client.get(f"/api/v1/organizations/{org}/join-requests", headers=as_(demo, seed.MGR_A)).json()["items"]
    assert [w["full_name"] for w in waiting] == ["Meera Joshi"]
    approved = client.post(f"/api/v1/organizations/{org}/join-requests/{waiting[0]['id']}/approve", headers=as_(demo, seed.MGR_A))
    assert approved.status_code == 200, approved.text
    assert client.get(f"/api/v1/organizations/{org}/maintenance-requests", headers=meera).status_code == 200
    mine = client.get("/api/v1/organizations/me", headers=meera).json()
    assert mine[0]["home_label"] == "A-102 · Tower A"


def test_6_owner_invites_managers_but_managers_cannot(demo) -> None:
    client, org = demo["client"], demo["org"]
    towers = {b["name"]: b["id"] for b in client.get(f"/api/v1/organizations/{org}/area-options", headers=as_(demo, seed.OWNER)).json()["buildings"]}
    body = {"email": "new.manager@greenvalley.test", "role": "MANAGER", "area": {"building_ids": [towers["Tower B"]]}}
    assert client.post(f"/api/v1/organizations/{org}/invitations", json=body, headers=as_(demo, seed.MGR_A)).status_code == 403
    sent = client.post(f"/api/v1/organizations/{org}/invitations", json=body, headers=as_(demo, seed.OWNER))
    assert sent.status_code == 201 and sent.json()["invitation"]["area_label"] == "Tower B"


def test_7_tower_a_manager_cannot_place_people_in_tower_b(demo) -> None:
    client, org = demo["client"], demo["org"]
    body = {"email": "someone@greenvalley.test", "role": "RESIDENT", "room_id": flat_id(demo, "B-102")}
    assert client.post(f"/api/v1/organizations/{org}/invitations", json=body, headers=as_(demo, seed.MGR_A)).status_code == 403


def test_8_a_visitor_reports_by_qr_code_and_follows_the_ticket(demo) -> None:
    client = demo["client"]
    tracked = client.get(f"/api/v1/public/track/{demo['info']['ticket']}")
    assert tracked.status_code == 200
    assert tracked.json()["title"] == "Clubhouse gate light not working"
    assert "Sunil" not in str(tracked.json())  # no names on the public page


def test_9_harbour_hq_sees_plans_and_counts_but_no_names(demo) -> None:
    client, org = demo["client"], demo["org"]
    hq = as_(demo, "hq@harbour.test", hq=True)
    detail = client.get(f"/api/v1/platform/organizations/{org}", headers=hq)
    assert detail.status_code == 200
    assert detail.json()["plan"] == "GROWTH" and detail.json()["member_count"] >= 8
    assert "@" not in str(detail.json())
    assert client.get(f"/api/v1/organizations/{org}/maintenance-requests", headers=hq).status_code in (403, 404)


def test_11_bookings_go_to_the_manager_of_that_place(demo) -> None:
    client, org = demo["client"], demo["org"]
    pending_a = client.get(f"/api/v1/organizations/{org}/bookings", params={"status": "PENDING", "manager": "true"}, headers=as_(demo, seed.MGR_A))
    pending_b = client.get(f"/api/v1/organizations/{org}/bookings", params={"status": "PENDING", "manager": "true"}, headers=as_(demo, seed.MGR_B))
    assert pending_a.status_code == 200, pending_a.text
    assert [b["purpose"] for b in pending_a.json()["items"]] == ["Birthday party"]
    assert pending_b.json()["items"] == []


def test_10_one_person_can_work_in_two_workspaces(demo) -> None:
    mine = demo["client"].get("/api/v1/organizations/me", headers=as_(demo, seed.ELECTRICIAN)).json()
    assert {m["organization_name"] for m in mine} == {"Green Valley Apartments", "Sunshine Hostel"}
    with demo["db"]() as database:
        assert database.scalar(select(Organization.plan).where(Organization.id == demo["hostel"])) == "TRIAL"
