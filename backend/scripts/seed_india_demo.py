"""Seed a realistic Indian housing society so every Harbour screen has data.

Run from the backend folder (after `alembic upgrade head`):
    python scripts/seed_india_demo.py

Creates "Sunrise Residency, Pune" with an owner (Organization Admin), two
managers, four maintenance staff and ten residents, two towers with wings,
floors and flats, shared amenities, complaints at every stage, a public QR
report, announcements, bookings, resident messages and building contacts.
Everything goes through the real API, so history, notifications and checks
are genuine. Safe to re-run: it does nothing if the society already exists.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, update  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.enums import MembershipRole, MembershipStatus, OrganizationType  # noqa: E402
from app.db.models import (  # noqa: E402
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    User,
)
from app.db.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services import qr_codes  # noqa: E402

PASSWORD = "Sunrise-demo-2026"
SLUG = "sunrise-residency-pune"
DOMAIN = "sunrise.test"

PEOPLE = [
    # (email local part, full name, role, note shown in the summary)
    ("rajesh.sharma", "Rajesh Kumar Sharma", MembershipRole.ORGANIZATION_ADMIN, "Society owner / secretary"),
    ("priya.nair", "Priya Nair", MembershipRole.MANAGER, "Facility manager"),
    ("arjun.mehta", "Arjun Mehta", MembershipRole.MANAGER, "Estate manager"),
    ("ramesh.yadav", "Ramesh Yadav", MembershipRole.STAFF, "Plumber"),
    ("suresh.patil", "Suresh Patil", MembershipRole.STAFF, "Electrician"),
    ("lakshmi.iyer", "Lakshmi Iyer", MembershipRole.STAFF, "Housekeeping supervisor"),
    ("imran.khan", "Mohammed Imran Khan", MembershipRole.STAFF, "Carpenter"),
    ("ananya.gupta", "Ananya Gupta", MembershipRole.RESIDENT, "Flat A-101"),
    ("vikram.singh", "Vikram Singh", MembershipRole.RESIDENT, "Flat A-102"),
    ("sneha.reddy", "Sneha Reddy", MembershipRole.RESIDENT, "Flat A-201"),
    ("rohan.desai", "Rohan Desai", MembershipRole.RESIDENT, "Flat A-202"),
    ("neha.kapoor", "Neha Kapoor", MembershipRole.RESIDENT, "Flat A-301"),
    ("kavya.menon", "Kavya Menon", MembershipRole.RESIDENT, "Flat B-101"),
    ("aditya.joshi", "Aditya Joshi", MembershipRole.RESIDENT, "Flat B-102"),
    ("pooja.chatterjee", "Pooja Chatterjee", MembershipRole.RESIDENT, "Flat B-201"),
    ("karthik.subramanian", "Karthik Subramanian", MembershipRole.RESIDENT, "Flat B-202"),
    ("siddharth.rao", "Siddharth Rao", MembershipRole.RESIDENT, "Flat B-301"),
]


def email(local: str) -> str:
    return f"{local}@{DOMAIN}"


def print_accounts() -> None:
    print("\nSunrise Residency, Pune — demo accounts (password for all: %s)\n" % PASSWORD)
    for local, name, role, note in PEOPLE:
        print(f"  {role.value:<19} {email(local):<36} {name} — {note}")
    print()


def create_people() -> int:
    with SessionLocal() as db:
        if db.scalar(select(Organization.id).where(Organization.slug == SLUG)) is not None:
            return 0
        org = Organization(
            name="Sunrise Residency, Pune",
            slug=SLUG,
            organization_type=OrganizationType.RESIDENTIAL,
            settings={"timezone": "Asia/Kolkata", "default_language": "en", "contact_email": "office@sunrise.test"},
        )
        db.add(org)
        db.flush()
        hashed = hash_password(PASSWORD)
        for local, name, role, _note in PEOPLE:
            user = db.scalar(select(User).where(User.email == email(local)))
            if user is None:
                user = User(email=email(local), full_name=name, password_hash=hashed, is_active=True)
                db.add(user)
                db.flush()
            db.add(
                OrganizationMembership(
                    organization_id=org.id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE
                )
            )
        db.commit()
        return org.id


class Api:
    def __init__(self, client: TestClient, org_id: int) -> None:
        self.client = client
        self.base = f"/api/v1/organizations/{org_id}"
        self.tokens: dict[str, dict[str, str]] = {}

    def as_(self, local: str) -> dict[str, str]:
        if local not in self.tokens:
            r = self.client.post("/api/v1/auth/login", json={"email": email(local), "password": PASSWORD})
            r.raise_for_status()
            self.tokens[local] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tokens[local]

    def call(self, who: str, method: str, path: str, expect=(200, 201), **kwargs):
        r = self.client.request(method, self.base + path, headers=self.as_(who), **kwargs)
        if r.status_code not in expect:
            raise RuntimeError(f"{who} {method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None


def seed(api: Api) -> None:
    mgr, mgr2, owner = "priya.nair", "arjun.mehta", "rajesh.sharma"

    # ---- Society profile and building information
    api.call(mgr, "PATCH", "/information/profile", json={
        "building_name": "Sunrise Residency",
        "introduction": "A 2-tower gated community in Baner, Pune.",
        "address": "Survey No. 42, Baner Road, Baner, Pune, Maharashtra 411045",
        "contact_email": "office@sunrise.test",
        "contact_phone": "+91 20 4000 1234",
        "office_hours": "Mon–Sat, 9:00 AM – 6:00 PM (Society office, Tower A ground floor)",
        "maintenance_contact": "Priya Nair (Facility manager) – +91 98220 11223",
        "general_notices": "Visitors must register at the main gate. Garbage collection: 7–9 AM daily.",
    })
    contacts = [
        ("Main gate security", "SECURITY", "+91 98220 10001", True),
        ("Society office", "MANAGEMENT", "+91 20 4000 1234", False),
        ("Ramesh Yadav (Plumber)", "MAINTENANCE", "+91 98220 10002", False),
        ("Suresh Patil (Electrician)", "MAINTENANCE", "+91 98220 10003", False),
        ("Ambulance – dial 108", "OTHER", None, True),
        ("Fire brigade – dial 101", "OTHER", None, True),
    ]
    for order, (name, category, phone, emergency) in enumerate(contacts):
        api.call(mgr, "POST", "/information/contacts", json={
            "display_name": name, "category": category, "phone": phone,
            "description": "National emergency number" if phone is None else None,
            "is_emergency": emergency, "display_order": order, "is_published": True,
        })
    api.call(mgr, "POST", "/information/publish")

    # ---- Buildings, wings, floors and flats
    flats: dict[str, int] = {}
    for tower in ("A", "B"):
        building = api.call(mgr, "POST", "/buildings", json={
            "name": f"Tower {tower}", "code": f"T{tower}", "address": "Sunrise Residency, Baner, Pune",
        })
        wing = api.call(mgr, "POST", f"/buildings/{building['id']}/blocks", json={"name": f"{tower} Wing"})
        for floor_no in (1, 2, 3):
            floor = api.call(mgr, "POST", f"/buildings/{building['id']}/floors", json={
                "floor_number": floor_no, "floor_label": f"{floor_no}{'st' if floor_no == 1 else 'nd' if floor_no == 2 else 'rd'} floor",
                "block_id": wing["id"],
            })
            for unit in (1, 2):
                name = f"{tower}-{floor_no}0{unit}"
                flat = api.call(mgr, "POST", "/spaces", json={
                    "name": name, "room_type": "ACCOMMODATION", "capacity": 4,
                    "description": "2 BHK flat", "amenities": [], "is_bookable": False,
                    "is_active": True, "floor_id": floor["id"],
                })
                flats[name] = flat["id"]
        if tower == "A":
            tower_a = building["id"]

    amenities = {}
    for name, kind, capacity, bookable, items in [
        ("Community Hall", "EVENT", 80, True, ["Sound system", "Projector", "Chairs"]),
        ("Gymnasium", "GYM", 15, True, ["Treadmill", "Weights"]),
        ("Rooftop Study Room", "STUDY", 10, True, ["Wi-Fi", "Whiteboard"]),
        ("Laundry Room", "LAUNDRY", 6, False, ["4 washing machines", "2 dryers"]),
    ]:
        space = api.call(mgr, "POST", "/spaces", json={
            "name": name, "room_type": kind, "capacity": capacity, "amenities": items,
            "is_bookable": bookable, "is_active": True, "building_id": tower_a,
            "description": f"{name} for all residents",
        })
        amenities[name] = space["id"]

    staff_ids = {
        m["email"].split("@")[0]: m["id"]
        for m in api.call(mgr, "GET", "/members")
        if m["role"] == "STAFF"
    }

    # ---- Complaints at every stage: (resident, flat, title, details, category, days ago, flow)
    complaints = [
        ("ananya.gupta", "A-101", "Kitchen sink leaking", "Water dripping under the kitchen sink since yesterday night.", "PLUMBING", 12, ("ramesh.yadav", "complete")),
        ("vikram.singh", "A-102", "Ceiling fan not working", "Bedroom fan stopped working, regulator seems fine.", "ELECTRICAL", 3, ("suresh.patil", "start")),
        ("sneha.reddy", "A-201", "Main door lock broken", "Key does not turn in the main door lock.", "CARPENTRY", 5, ("imran.khan", "hold")),
        ("rohan.desai", "A-202", "Water seepage in bedroom wall", "Damp patch growing on the bedroom wall near the window.", "PLUMBING", 1, None),
        ("neha.kapoor", "A-301", "AC not cooling", "Split AC in the hall runs but does not cool.", "HVAC", 0, None),
        ("kavya.menon", "B-101", "Geyser not heating", "Bathroom geyser trips the MCB when switched on.", "ELECTRICAL", 8, ("suresh.patil", "complete")),
        ("pooja.chatterjee", "B-201", "Cockroach problem in kitchen", "Need pest control for the kitchen and utility area.", "CLEANING", 4, ("lakshmi.iyer", "assign")),
        ("karthik.subramanian", "B-202", "Bathroom tiles cracked", "Two floor tiles cracked near the shower area.", "CARPENTRY", 20, ("imran.khan", "complete")),
        ("aditya.joshi", "B-102", "Window glass cracked", "Bedroom window pane has a crack.", "CARPENTRY", 2, "cancel"),
        ("siddharth.rao", "B-301", "Low water pressure", "Very low water pressure in all taps since Monday.", "PLUMBING", 6, ("ramesh.yadav", "start")),
    ]
    created: list[tuple[int, int, bool]] = []
    for resident, flat, title, details, category, days_ago, flow in complaints:
        req = api.call(resident, "POST", "/maintenance-requests", json={
            "title": title, "description": details, "category": category, "room_id": flats[flat],
        })
        rid = req["id"]
        completed = False
        if flow == "cancel":
            api.call(resident, "POST", f"/maintenance-requests/{rid}/cancel")
        elif flow:
            staff, stage = flow
            api.call(mgr, "POST", f"/maintenance-requests/{rid}/assignments", json={"staff_membership_id": staff_ids[staff]})
            if stage in ("start", "hold", "complete"):
                api.call(staff, "POST", f"/maintenance-requests/{rid}/start")
                api.call(staff, "POST", f"/maintenance-requests/{rid}/notes", json={"note": "Inspected the issue on site."})
            if stage == "hold":
                api.call(staff, "POST", f"/maintenance-requests/{rid}/hold", json={"note": "Waiting for a replacement lock from the vendor."})
            if stage == "complete":
                api.call(staff, "POST", f"/maintenance-requests/{rid}/notes", json={"note": "Fixed and tested with the resident."})
                api.call(staff, "POST", f"/maintenance-requests/{rid}/complete")
                completed = True
        created.append((rid, days_ago, completed))

    # Manager-raised high-priority job
    lift = api.call(mgr2, "POST", "/maintenance-requests", json={
        "title": "Tower B lift making grinding noise",
        "description": "Lift 1 in Tower B makes a grinding noise between floors 2 and 3. AMC vendor to be called.",
        "category": "SAFETY", "priority": "HIGH",
    })
    api.call(mgr2, "POST", f"/maintenance-requests/{lift['id']}/assignments", json={"staff_membership_id": staff_ids["suresh.patil"]})
    created.append((lift["id"], 1, False))

    # ---- Room QR codes; one anonymous report from the laundry QR
    captured: list[str] = []
    original_png = qr_codes._qr_png
    qr_codes._qr_png = lambda payload: (captured.append(payload), original_png(payload))[1]
    try:
        for target in ("Laundry Room", "Gymnasium"):
            api.call(mgr, "POST", "/qr-codes", json={"target_type": "ROOM", "target_id": amenities[target]})
        api.call(mgr, "POST", "/qr-codes", json={"target_type": "ROOM", "target_id": flats["A-101"]})
    finally:
        qr_codes._qr_png = original_png
    laundry_token = captured[0].rsplit("/", 1)[1]
    api.client.post(f"/api/v1/public/qr/{laundry_token}/reports", data={
        "reporter_name": "Sunil Pawar (security guard)",
        "reporter_contact": "+91 98220 10001",
        "category": "APPLIANCE",
        "title": "Washing machine 2 not draining",
        "description": "Machine 2 stops mid-cycle with water still inside. Notice put on the machine.",
    }).raise_for_status()

    # ---- Announcements
    announcements = [
        ("Water supply interruption on Saturday", "MAINTENANCE", "ALL",
         "Water supply will be off on Saturday from 10 AM to 2 PM for overhead tank cleaning. Please store water in advance.", False, True),
        ("Diwali celebration in the Community Hall", "EVENT", "ALL",
         "Join us for Diwali celebrations on 1st November, 6 PM onwards — rangoli competition, snacks and fireworks in the designated area.", True, True),
        ("Lift AMC visit – Tower B", "MAINTENANCE", "STAFF",
         "The lift AMC technician visits Tuesday 11 AM. Suresh to accompany and report findings.", False, True),
        ("Revised monthly maintenance charges", "POLICY", "RESIDENTS",
         "Draft: the committee proposes revised maintenance charges from April. Details to follow.", False, False),
    ]
    for title, category, audience, body, pinned, publish in announcements:
        ann = api.call(mgr, "POST", "/announcements", json={
            "title": title, "body": body, "category": category, "audience": audience, "is_pinned": pinned,
        })
        if publish:
            api.call(mgr, "POST", f"/announcements/{ann['id']}/publish")

    # ---- Bookings (dates in the coming week, local time)
    day = lambda n: (datetime.now(UTC) + timedelta(days=n)).date().isoformat()  # noqa: E731
    hall = api.call("ananya.gupta", "POST", f"/spaces/{amenities['Community Hall']}/bookings", json={
        "start_local": f"{day(3)}T18:00", "end_local": f"{day(3)}T21:00",
        "purpose": "Daughter's birthday party", "attendee_count": 40,
    })
    api.call(mgr, "POST", f"/bookings/{hall['id']}/confirm")
    api.call("rohan.desai", "POST", f"/spaces/{amenities['Gymnasium']}/bookings", json={
        "start_local": f"{day(1)}T07:00", "end_local": f"{day(1)}T08:00", "purpose": "Personal training session", "attendee_count": 2,
    })
    study = api.call("kavya.menon", "POST", f"/spaces/{amenities['Rooftop Study Room']}/bookings", json={
        "start_local": f"{day(2)}T22:00", "end_local": f"{day(2)}T23:30", "purpose": "Group study", "attendee_count": 6,
    })
    api.call(mgr, "POST", f"/bookings/{study['id']}/reject", json={"reason": "The study room closes at 10 PM. Please choose an earlier slot."})
    api.call("neha.kapoor", "POST", f"/spaces/{amenities['Rooftop Study Room']}/bookings", json={
        "start_local": f"{day(4)}T16:00", "end_local": f"{day(4)}T18:00", "purpose": "CA exam preparation", "attendee_count": 3,
    })

    # ---- Resident messages to the management
    conv = api.call("vikram.singh", "POST", "/conversations", json={
        "subject": "Second car parking slot", "body": "Namaste, can I get a second parking slot in the basement? I'm happy to pay the charges.",
    })
    api.call(mgr, "POST", f"/conversations/{conv['id']}/messages", json={
        "body": "Hi Vikram, two slots are free in B2. Please visit the society office to complete the form.",
    })
    api.call("sneha.reddy", "POST", "/conversations", json={
        "subject": "Noise from the flat above after 11 PM", "body": "There is loud furniture-moving noise from A-301 late at night. Could you please speak to them?",
    })

    # ---- Spread complaints over the last few weeks so analytics look realistic
    now = datetime.now(UTC)
    with SessionLocal() as db:
        for rid, days_ago, completed in created:
            opened = now - timedelta(days=days_ago, hours=3)
            db.execute(update(MaintenanceRequest).where(MaintenanceRequest.id == rid).values(created_at=opened))
            history = db.scalars(
                select(MaintenanceRequestStatusHistory)
                .where(MaintenanceRequestStatusHistory.maintenance_request_id == rid)
                .order_by(MaintenanceRequestStatusHistory.id)
            ).all()
            step = timedelta(hours=6 if completed else 2)
            for index, entry in enumerate(history):
                entry.created_at = opened + step * index
            if completed:
                db.execute(
                    update(MaintenanceRequest)
                    .where(MaintenanceRequest.id == rid)
                    .values(completed_at=opened + step * max(len(history) - 1, 1))
                )
        db.commit()


def main() -> None:
    org_id = create_people()
    if not org_id:
        print("Sunrise Residency already exists — nothing to do.")
        print_accounts()
        return
    with TestClient(app) as client:
        seed(Api(client, org_id))
    print("Sunrise Residency, Pune created with buildings, flats, complaints, bookings and more.")
    print_accounts()


if __name__ == "__main__":
    main()
