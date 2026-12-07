#!/usr/bin/env python3
"""Green Valley demo: one clear story for showing Harbour to someone new.

Run from the backend folder on an EMPTY, migrated database:
    .\\.venv\\Scripts\\python.exe -m alembic upgrade head
    .\\.venv\\Scripts\\python.exe scripts\\seed_green_valley.py

Every email says the person's role. Same password for everyone: GreenValley-2026
(except Harbour HQ, the platform admin, whose password is never shared: see below)

Harbour HQ ............ hq@harbour.test  (password: DEMO_HQ_PASSWORD, or a random one printed once)
Green Valley Apartments (Tower A and Tower B, 6 flats each, a Clubhouse)
  owner@greenvalley.test ......... Anita Sharma   Owner
  coadmin@greenvalley.test ....... Vikram Rao     Co-admin (backup owner)
  manager.a@greenvalley.test ..... Priya Nair     Manager, Tower A + common areas (Clubhouse)
  manager.b@greenvalley.test ..... Arjun Mehta    Manager, Tower B only
  plumber@greenvalley.test ....... Ramesh Yadav   Technician, Plumbing team, Tower A
  electrician@greenvalley.test ... Suresh Patil   Technician, Electrical team, whole society
  resident.a101@greenvalley.test . Ananya Gupta   Resident, flat A-101
  resident.b201@greenvalley.test . Kabir Khan     Resident, flat B-201
Sunshine Hostel (second workspace)
  owner@sunshinehostel.test ...... Meena Iyer     Owner
  electrician@greenvalley.test also works here (shows the workspace picker)

Everything else is made through the real API so history and notifications are real.
"""

from __future__ import annotations

import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType, SubscriptionStatus  # noqa: E402
from app.db.models import Organization, OrganizationMembership, User  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services import qr_codes  # noqa: E402

PASSWORD = "GreenValley-2026"
# The platform admin (Harbour HQ) must not share the public demo password. Set DEMO_HQ_PASSWORD
# privately (for example in Render's environment settings); otherwise a random one is made and
# printed once in the seed output, which only the site owner can see.
HQ_PASSWORD = os.environ.get("DEMO_HQ_PASSWORD") or secrets.token_urlsafe(18)
HQ_PASSWORD_GENERATED = not os.environ.get("DEMO_HQ_PASSWORD")
GV = "green-valley"
HOSTEL = "sunshine-hostel"

PEOPLE = [
    # email, name, role in Green Valley
    ("owner@greenvalley.test", "Anita Sharma", MembershipRole.OWNER),
    ("coadmin@greenvalley.test", "Vikram Rao", MembershipRole.ORGANIZATION_ADMIN),
    ("manager.a@greenvalley.test", "Priya Nair", MembershipRole.MANAGER),
    ("manager.b@greenvalley.test", "Arjun Mehta", MembershipRole.MANAGER),
    ("plumber@greenvalley.test", "Ramesh Yadav", MembershipRole.STAFF),
    ("electrician@greenvalley.test", "Suresh Patil", MembershipRole.STAFF),
    ("resident.a101@greenvalley.test", "Ananya Gupta", MembershipRole.RESIDENT),
    ("resident.b201@greenvalley.test", "Kabir Khan", MembershipRole.RESIDENT),
]


def create_people() -> tuple[int, int]:
    with SessionLocal() as db:
        if db.scalar(select(func.count(User.id))):
            raise SystemExit("This database already has people in it. Use a new, empty database (see RUNNING.md).")
        hashed = hash_password(PASSWORD)
        users: dict[str, User] = {}
        for email, name, _role in PEOPLE + [("owner@sunshinehostel.test", "Meena Iyer", None)]:
            users[email] = User(email=email, full_name=name, password_hash=hashed, is_active=True)
            db.add(users[email])
        db.add(User(email="hq@harbour.test", full_name="Harbour HQ", password_hash=hash_password(HQ_PASSWORD), is_active=True, is_platform_admin=True))
        db.flush()

        gv = Organization(
            name="Green Valley Apartments", slug=GV, organization_type=OrganizationType.RESIDENTIAL,
            template_key="residential", plan="GROWTH", subscription_status=SubscriptionStatus.ACTIVE,
            billing_contact_email="owner@greenvalley.test",
            settings={"timezone": "Asia/Kolkata", "default_language": "en", "contact_email": "office@greenvalley.test"},
        )
        hostel = Organization(
            name="Sunshine Hostel", slug=HOSTEL, organization_type=OrganizationType.HOSTEL,
            template_key="hostel", plan="TRIAL", subscription_status=SubscriptionStatus.TRIAL,
            settings={"timezone": "Asia/Kolkata", "default_language": "en"},
        )
        db.add_all([gv, hostel])
        db.flush()
        for email, _name, role in PEOPLE:
            db.add(OrganizationMembership(
                organization_id=gv.id, user_id=users[email].id, role=role, status=MembershipStatus.ACTIVE,
                is_backup_owner=email.startswith("coadmin"),
                position_key="technician" if role == MembershipRole.STAFF else None,
            ))
        db.add(OrganizationMembership(organization_id=hostel.id, user_id=users["owner@sunshinehostel.test"].id,
                                      role=MembershipRole.OWNER, status=MembershipStatus.ACTIVE))
        db.add(OrganizationMembership(organization_id=hostel.id, user_id=users["electrician@greenvalley.test"].id,
                                      role=MembershipRole.STAFF, status=MembershipStatus.ACTIVE))
        db.commit()
        return gv.id, hostel.id


class Api:
    def __init__(self, client: TestClient, org_id: int) -> None:
        self.client = client
        self.org_id = org_id
        self.tokens: dict[str, dict[str, str]] = {}

    def auth(self, who: str) -> dict[str, str]:
        if who not in self.tokens:
            r = self.client.post("/api/v1/auth/login", json={"email": who, "password": PASSWORD})
            r.raise_for_status()
            self.tokens[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tokens[who]

    def call(self, who: str, method: str, path: str, expect=(200, 201, 204), org: bool = True, **kwargs):
        url = (f"/api/v1/organizations/{self.org_id}" if org else "/api/v1") + path
        r = self.client.request(method, url, headers=self.auth(who) if who else {}, **kwargs)
        if r.status_code not in expect:
            raise RuntimeError(f"{who} {method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None


OWNER, MGR_A, MGR_B = "owner@greenvalley.test", "manager.a@greenvalley.test", "manager.b@greenvalley.test"
PLUMBER, ELECTRICIAN = "plumber@greenvalley.test", "electrician@greenvalley.test"
ANANYA, KABIR = "resident.a101@greenvalley.test", "resident.b201@greenvalley.test"


def seed_green_valley(api: Api) -> dict:
    out: dict = {}
    api.call(OWNER, "PATCH", "/information/profile", json={
        "building_name": "Green Valley Apartments",
        "introduction": "Two towers, twelve flats and a clubhouse. This is Harbour's demo society.",
        "address": "Sector 62, Noida, Uttar Pradesh 201309",
        "contact_email": "office@greenvalley.test",
        "contact_phone": "+91 120 400 6200",
        "office_hours": "Mon–Sat, 9 AM – 6 PM (Clubhouse office)",
        "maintenance_contact": "Tower A: Priya Nair · Tower B: Arjun Mehta",
        "general_notices": "Visitors register at the gate. Clubhouse bookings need manager approval.",
    })
    api.call(OWNER, "POST", "/information/contacts", json={
        "display_name": "Main gate security", "category": "SECURITY", "phone": "+91 98100 00001",
        "is_emergency": True, "display_order": 0, "is_published": True,
    })
    api.call(OWNER, "POST", "/information/publish")

    # Buildings, floors, flats; the Clubhouse belongs to no tower (a common area).
    flats: dict[str, int] = {}
    towers: dict[str, int] = {}
    for tower in ("A", "B"):
        building = api.call(OWNER, "POST", "/buildings", json={"name": f"Tower {tower}", "code": f"T{tower}", "address": "Green Valley, Sector 62"})
        towers[tower] = building["id"]
        for floor_no in (1, 2, 3):
            floor = api.call(OWNER, "POST", f"/buildings/{building['id']}/floors", json={"floor_number": floor_no, "floor_label": f"Floor {floor_no}"})
            for unit in (1, 2):
                name = f"{tower}-{floor_no}0{unit}"
                flats[name] = api.call(OWNER, "POST", "/spaces", json={
                    "name": name, "room_type": "ACCOMMODATION", "capacity": 4, "description": "2 BHK flat",
                    "amenities": [], "is_bookable": False, "is_active": True, "floor_id": floor["id"],
                })["id"]
    clubhouse = api.call(OWNER, "POST", "/spaces", json={
        "name": "Clubhouse", "room_type": "EVENT", "capacity": 60, "amenities": ["Chairs", "Sound system"],
        "is_bookable": True, "is_active": True, "description": "Party hall for residents (common area)",
    })["id"]
    gym = api.call(OWNER, "POST", "/spaces", json={
        "name": "Gym", "room_type": "GYM", "capacity": 10, "amenities": ["Treadmill", "Weights"],
        "is_bookable": True, "is_active": True, "building_id": towers["A"], "description": "Tower A ground floor",
    })["id"]

    members = {m["email"]: m["id"] for m in api.call(OWNER, "GET", "/members")}

    # Working areas: each manager runs one tower; the plumber works in Tower A.
    def area(email: str, tower: str, common: bool = False) -> None:
        api.call(OWNER, "PUT", f"/members/{members[email]}/area", json={
            "whole_organization": False, "common_areas": common, "building_ids": [towers[tower]], "floor_ids": [],
        })
    area(MGR_A, "A", common=True)  # Priya also runs the Clubhouse
    area(MGR_B, "B")
    area(PLUMBER, "A")

    # Residents' flats.
    api.call(OWNER, "PUT", f"/members/{members[ANANYA]}/home", json={"room_id": flats["A-101"]})
    api.call(OWNER, "PUT", f"/members/{members[KABIR]}/home", json={"room_id": flats["B-201"]})

    # Teams: Plumbing (jobs go straight to the plumber), Electrical (the team picks jobs up).
    teams = {t["name"]: t for t in api.call(OWNER, "POST", "/teams/template")["teams"]}
    api.call(OWNER, "PATCH", f"/teams/{teams['Plumbing']['id']}", json={"auto_assign": True})
    api.call(OWNER, "POST", f"/teams/{teams['Plumbing']['id']}/members", json={"membership_id": members[PLUMBER]})
    api.call(OWNER, "POST", f"/teams/{teams['Electrical']['id']}/members", json={"membership_id": members[ELECTRICIAN]})

    # Requests in different states.
    def report(who: str, title: str, details: str, category: str, flat: str | None) -> int:
        body = {"title": title, "description": details, "category": category}
        if flat:
            body["room_id"] = flats[flat]
        return api.call(who, "POST", "/maintenance-requests", json=body)["id"]

    old = report(ANANYA, "Kitchen exhaust fan not working", "The fan makes no sound when switched on.", "ELECTRICAL", "A-101")
    api.call(ELECTRICIAN, "POST", f"/maintenance-requests/{old}/claim")
    api.call(ELECTRICIAN, "POST", f"/maintenance-requests/{old}/start")
    api.call(ELECTRICIAN, "POST", f"/maintenance-requests/{old}/notes", json={"note": "Capacitor replaced."})
    api.call(ELECTRICIAN, "POST", f"/maintenance-requests/{old}/complete")
    tap = report(ANANYA, "Bathroom tap leaking", "Water keeps dripping from the wash-basin tap.", "PLUMBING", "A-101")
    api.call(PLUMBER, "POST", f"/maintenance-requests/{tap}/start")
    report(KABIR, "Bedroom light flickering", "The tube light flickers every few seconds.", "ELECTRICAL", "B-201")
    report(KABIR, "Main door handle loose", "The handle turns but the latch sticks.", "GENERAL", "B-201")
    out["requests"] = 4

    # QR codes for the Clubhouse and the Gym; one visitor report from the Clubhouse.
    captured: list[str] = []
    original = qr_codes._qr_png
    qr_codes._qr_png = lambda payload: (captured.append(payload), original(payload))[1]
    try:
        api.call(MGR_A, "POST", "/qr-codes", json={"target_type": "ROOM", "target_id": gym})
        api.call(OWNER, "POST", "/qr-codes", json={"target_type": "ROOM", "target_id": clubhouse})
    finally:
        qr_codes._qr_png = original
    out["qr_gym"], out["qr_clubhouse"] = captured[0], captured[1]
    receipt = api.client.post(f"/api/v1/public/qr/{captured[1].rsplit('/', 1)[1]}/reports", data={
        "reporter_name": "Sunil (delivery partner)", "reporter_contact": "+91 98100 00002",
        "category": "ELECTRICAL", "title": "Clubhouse gate light not working",
        "description": "The light above the clubhouse gate is off; the path is dark at night.",
    })
    receipt.raise_for_status()
    out["ticket"] = receipt.json()["ticket"]

    # Notice, booking (waiting for approval) and a message to the management.
    notice = api.call(MGR_A, "POST", "/announcements", json={
        "title": "Water tank cleaning on Saturday", "category": "MAINTENANCE", "audience": "ALL", "is_pinned": True,
        "body": "Water will be off on Saturday from 10 AM to 1 PM while the tanks are cleaned. Please store water.",
    })
    api.call(MGR_A, "POST", f"/announcements/{notice['id']}/publish")
    day = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
    api.call(ANANYA, "POST", f"/spaces/{clubhouse}/bookings", json={
        "start_local": f"{day}T18:00", "end_local": f"{day}T21:00", "purpose": "Birthday party", "attendee_count": 25,
    })
    api.call(KABIR, "POST", "/conversations", json={
        "subject": "Parking slot for a second car", "body": "Hello, is a second parking slot available in Tower B?",
    })

    # Joining: a join code for Tower A, one person waiting for approval, one pending invite.
    code = api.call(MGR_A, "POST", "/join-codes", json={"building_id": towers["A"], "expires_in_days": 90})["code"]
    out["join_code"] = code
    api.call("", "POST", f"/public/join/{code}", org=False, json={
        "full_name": "Meera Joshi", "email": "new.resident@greenvalley.test", "password": PASSWORD,
        "room_id": flats["A-102"], "note": "Moved into A-102 this week.",
    })
    invite = api.call(MGR_B, "POST", "/invitations", json={
        "email": "invited.resident@greenvalley.test", "role": "RESIDENT", "full_name": "Rohan Das", "room_id": flats["B-202"],
    })
    out["invite_url"] = invite["invite_url"]
    return out


def seed_hostel(client: TestClient, org_id: int) -> None:
    api = Api(client, org_id)
    owner = "owner@sunshinehostel.test"
    block = api.call(owner, "POST", "/buildings", json={"name": "Main Block", "code": "MB", "address": "Knowledge Park, Greater Noida"})
    for name in ("Room 101", "Room 102"):
        api.call(owner, "POST", "/spaces", json={
            "name": name, "room_type": "ACCOMMODATION", "capacity": 2, "amenities": [], "is_bookable": False,
            "is_active": True, "building_id": block["id"],
        })


def main() -> None:
    gv_id, hostel_id = create_people()
    with TestClient(app) as client:
        info = seed_green_valley(Api(client, gv_id))
        seed_hostel(client, hostel_id)
    print(__doc__.split("Everything else")[0].split("Every email")[1].join(["Every email", ""]))
    print(f"Join code (Tower A) ......... {info['join_code']}")
    print(f"Visitor's QR ticket ......... {info['ticket']}")
    print(f"Pending invite (Rohan Das) .. {info['invite_url']}")
    print(f"Gym QR link ................. {info['qr_gym']}")
    print(f"Clubhouse QR link ........... {info['qr_clubhouse']}")
    print("Waiting for approval ........ Meera Joshi (new.resident@greenvalley.test), flat A-102")
    if HQ_PASSWORD_GENERATED:
        print(f"Harbour HQ password ......... {HQ_PASSWORD}  (generated once; save it now, it is not stored anywhere else)")
    else:
        print("Harbour HQ password ......... the value of DEMO_HQ_PASSWORD")


if __name__ == "__main__":
    main()
