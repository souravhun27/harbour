"""Organization Admin System and Control Centre tests.

Tests:
1. Role enum and support for multiple Organization Admins per organization.
2. Platform Admin creates organization with full metadata without being auto-assigned as member.
3. Assigning existing user to ORGANIZATION_ADMIN.
4. Inviting new administrator via email.
5. Safeguard: Removing or deactivating the last active ORGANIZATION_ADMIN is strictly prevented.
6. Removing an administrator succeeds when another active admin exists.
7. Repair duration metrics: accurate calculation distinguishing waiting time, active repair duration, and total resolution time.
8. Organization Admin Control Centre services (overview, managers, staff, buildings, analytics, reports).
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.db.enums import (
    MembershipRole,
    MembershipStatus,
    Priority,
    RequestStatus,
    RoomType,
)
from app.db.models import (
    Block,
    Building,
    Floor,
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    Room,
    User,
)
from app.db.session import build_engine
from app.services.org_admin_center import (
    calculate_repair_metrics,
    get_building_hierarchy_with_stats,
    get_manager_oversight,
    get_organization_overview,
    get_organization_reports,
    get_repair_analytics,
    get_room_detailed_history,
    get_staff_monitoring,
    list_complaints_register,
    list_members,
)
from app.services.platform_admin import (
    AdminConflict,
    AdminNotFound,
    assign_organization_admin,
    create_organization,
    list_eligible_admin_users,
    list_organization_admins,
    remove_organization_admin,
)


@pytest.fixture
def db(tmp_path: Path):
    engine = build_engine(f"sqlite:///{tmp_path / 'org_admin.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def platform_admin(db: Session) -> User:
    admin = User(
        email="platform@harbour.test",
        full_name="Platform Administrator",
        password_hash="pw",
        is_active=True,
        is_platform_admin=True,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def test_platform_admin_creates_organization_without_auto_membership(db: Session, platform_admin: User):
    org_data = create_organization(
        db,
        platform_admin,
        name="Apex Tower",
        organization_type="RESIDENTIAL",
        description="Premium residential complex",
        address="100 Skyline Boulevard",
        contact_email="apex@example.com",
        contact_phone="+1 555-0100",
    )
    assert org_data["id"] is not None
    assert org_data["name"] == "Apex Tower"

    org = db.get(Organization, org_data["id"])
    assert org.settings["address"] == "100 Skyline Boulevard"
    assert org.settings["contact_email"] == "apex@example.com"

    # Crucial safeguard: Platform Admin is NOT auto-added as a member
    members = db.query(OrganizationMembership).filter_by(organization_id=org.id).all()
    assert len(members) == 0


def _member(db: Session, org_id: int, email: str, name: str, role: MembershipRole) -> tuple[User, OrganizationMembership]:
    user = User(email=email, full_name=name, password_hash="pw", is_active=True)
    db.add(user)
    db.flush()
    membership = OrganizationMembership(
        organization_id=org_id, user_id=user.id, role=role, status=MembershipStatus.ACTIVE
    )
    db.add(membership)
    db.commit()
    return user, membership


def test_assign_and_multiple_org_admins(db: Session, platform_admin: User):
    # v2: co-admins are promoted from people who already belong to the workspace.
    org_data = create_organization(db, platform_admin, name="Marina Bay", organization_type="HOTEL")
    org_id = org_data["id"]
    _member(db, org_id, "owner@marina.com", "Owner", MembershipRole.OWNER)
    user1, _ = _member(db, org_id, "admin1@marina.com", "Admin One", MembershipRole.STAFF)
    user2, _ = _member(db, org_id, "admin2@marina.com", "Admin Two", MembershipRole.RESIDENT)

    adm1_res = assign_organization_admin(db, platform_admin, org_id, user1.id)
    assert adm1_res["total_admins"] == 2  # owner + first co-admin
    promoted = [a for a in adm1_res["administrators"] if a["user_id"] == user1.id][0]
    assert promoted["full_name"] == "Admin One"
    assert promoted["role"] == "ORGANIZATION_ADMIN"
    assert promoted["status"] == "ACTIVE"

    adm2_res = assign_organization_admin(db, platform_admin, org_id, user2.id)
    assert adm2_res["total_admins"] == 3
    assert sum(1 for a in adm2_res["administrators"] if a["is_owner"]) == 1

    # Someone outside the workspace cannot be pulled in as an admin.
    outsider = User(email="outsider@marina.com", full_name="Outsider", password_hash="pw", is_active=True)
    db.add(outsider)
    db.commit()
    with pytest.raises(AdminNotFound):
        assign_organization_admin(db, platform_admin, org_id, outsider.id)


def test_last_active_admin_safeguard(db: Session, platform_admin: User):
    org_data = create_organization(db, platform_admin, name="Grand Hotel", organization_type="HOTEL")
    org_id = org_data["id"]
    _, solo = _member(db, org_id, "solo@grand.com", "Solo Admin", MembershipRole.ORGANIZATION_ADMIN)

    # Without an owner, the only active admin can never be removed.
    with pytest.raises((AdminConflict, HTTPException)) as exc_info:
        remove_organization_admin(db, platform_admin, org_id, solo.id)
    assert "only active Organization Admin" in str(exc_info.value)

    # The owner is never removable through admin management.
    _, owner = _member(db, org_id, "owner@grand.com", "Owner", MembershipRole.OWNER)
    with pytest.raises(AdminConflict) as owner_exc:
        remove_organization_admin(db, platform_admin, org_id, owner.id)
    assert "owner cannot be removed" in str(owner_exc.value)

    # With the owner in place the co-admin can be removed.
    res = remove_organization_admin(db, platform_admin, org_id, solo.id)
    assert res["active_admins"] == 1


def test_eligible_users_query(db: Session, platform_admin: User):
    org_data = create_organization(db, platform_admin, name="Parkview", organization_type="RESIDENTIAL")
    org_id = org_data["id"]
    u1, _ = _member(db, org_id, "alice@test.com", "Alice Smith", MembershipRole.STAFF)
    _member(db, org_id, "bob@test.com", "Bob Jones", MembershipRole.RESIDENT)
    other = User(email="alice2@elsewhere.com", full_name="Alice Elsewhere", password_hash="pw", is_active=True)
    db.add(other)
    db.commit()

    # Search stays inside the workspace: Alice Elsewhere is not a member.
    res = list_eligible_admin_users(db, org_id, query="Alice")
    assert [row["user_id"] for row in res] == [u1.id]


def test_accurate_repair_duration_calculations(db: Session, platform_admin: User):
    org_data = create_organization(db, platform_admin, name="Metro Suites", organization_type="RESIDENTIAL")
    org_id = org_data["id"]

    reporter = User(email="resident@metro.com", full_name="Resident Jane", password_hash="pw", is_active=True)
    staff = User(email="staff@metro.com", full_name="Staff Tech", password_hash="pw", is_active=True)
    db.add_all([reporter, staff])
    db.commit()

    # Add memberships so foreign keys are satisfied
    db.add(OrganizationMembership(organization_id=org_id, user_id=reporter.id, role=MembershipRole.RESIDENT, status=MembershipStatus.ACTIVE))
    stf_mem = OrganizationMembership(organization_id=org_id, user_id=staff.id, role=MembershipRole.STAFF, status=MembershipStatus.ACTIVE)
    db.add(stf_mem)
    db.commit()

    base_time = datetime(2026, 11, 1, 10, 0, 0, tzinfo=timezone.utc)
    # T0: Reported at 10:00
    req = MaintenanceRequest(
        organization_id=org_id,
        created_by=reporter.id,
        title="Leaking Pipe in Bath",
        description="Water dripping steadily under basin",
        category="PLUMBING",
        priority=Priority.HIGH,
        status=RequestStatus.COMPLETED,
        created_at=base_time,
        completed_at=base_time + timedelta(hours=3),        # 13:00
    )
    db.add(req)
    db.flush()

    # T1: Assigned at 10:30
    assign_time = base_time + timedelta(minutes=30)
    # T2: Work started at 11:00 (1 hour after reported)
    start_time = base_time + timedelta(hours=1)

    assignment = MaintenanceAssignment(
        organization_id=org_id,
        maintenance_request_id=req.id,
        assigned_staff_membership_id=stf_mem.id,
        assigned_by_user_id=reporter.id,
        assigned_at=assign_time,
        accepted_at=start_time,
        status="ACTIVE",
    )
    db.add(assignment)

    # Status history transition 1: ASSIGNED at 10:30
    sh1 = MaintenanceRequestStatusHistory(
        organization_id=org_id,
        maintenance_request_id=req.id,
        actor_user_id=reporter.id,
        previous_status=RequestStatus.OPEN,
        new_status=RequestStatus.ASSIGNED,
        created_at=assign_time,
        note="Assigned to staff",
    )
    db.add(sh1)

    # Status history transition 2: IN_PROGRESS at 11:00
    sh2 = MaintenanceRequestStatusHistory(
        organization_id=org_id,
        maintenance_request_id=req.id,
        actor_user_id=staff.id,
        previous_status=RequestStatus.ASSIGNED,
        new_status=RequestStatus.IN_PROGRESS,
        created_at=start_time,
        note="Commencing pipe replacement",
    )
    db.add(sh2)
    db.commit()

    # Run calculate_repair_metrics
    metrics = calculate_repair_metrics(req)

    # Time to acknowledge: 30 minutes = 1800 seconds
    assert metrics["time_to_acknowledge_seconds"] == 1800

    # Time to assign: 30 minutes = 1800 seconds
    assert metrics["time_to_assign_seconds"] == 1800

    # Waiting time: assigned (10:30) to work started (11:00) = 30 minutes = 1800 seconds
    assert metrics["waiting_time_seconds"] == 1800

    # Active repair duration: work started (11:00) to resolved (13:00) = 2 hours = 7200 seconds
    assert metrics["active_repair_duration_seconds"] == 7200

    # Total resolution time: reported (10:00) to resolved (13:00) = 3 hours = 10800 seconds
    assert metrics["total_resolution_time_seconds"] == 10800


def test_org_admin_center_services(db: Session, platform_admin: User):
    org_data = create_organization(db, platform_admin, name="Highland Park", organization_type="RESIDENTIAL")
    org_id = org_data["id"]

    u_admin = User(email="admin@highland.com", full_name="Admin Chief", password_hash="pw", is_active=True)
    u_mgr = User(email="mgr@highland.com", full_name="Manager Mike", password_hash="pw", is_active=True)
    u_stf = User(email="stf@highland.com", full_name="Staff Sam", password_hash="pw", is_active=True)
    u_res = User(email="res@highland.com", full_name="Resident Rita", password_hash="pw", is_active=True)
    db.add_all([u_admin, u_mgr, u_stf, u_res])
    db.commit()

    # Add memberships
    db.add(OrganizationMembership(organization_id=org_id, user_id=u_admin.id, role=MembershipRole.ORGANIZATION_ADMIN, status=MembershipStatus.ACTIVE))
    db.add(OrganizationMembership(organization_id=org_id, user_id=u_mgr.id, role=MembershipRole.MANAGER, status=MembershipStatus.ACTIVE))
    db.add(OrganizationMembership(organization_id=org_id, user_id=u_stf.id, role=MembershipRole.STAFF, status=MembershipStatus.ACTIVE))
    db.add(OrganizationMembership(organization_id=org_id, user_id=u_res.id, role=MembershipRole.RESIDENT, status=MembershipStatus.ACTIVE))

    # Add building hierarchy
    bldg = Building(organization_id=org_id, name="Block A", code="BA")
    db.add(bldg)
    db.flush()
    blk = Block(organization_id=org_id, building_id=bldg.id, name="East Wing")
    db.add(blk)
    db.flush()
    fl = Floor(organization_id=org_id, building_id=bldg.id, block_id=blk.id, floor_number=1, floor_label="First Floor")
    db.add(fl)
    db.flush()
    rm = Room(organization_id=org_id, building_id=bldg.id, block_id=blk.id, floor_id=fl.id, name="101", room_type=RoomType.ACCOMMODATION, capacity=2)
    db.add(rm)
    db.flush()

    req = MaintenanceRequest(
        organization_id=org_id,
        room_id=rm.id,
        created_by=u_res.id,
        title="Leaky tap",
        description="Tap leaking",
        category="PLUMBING",
        priority=Priority.HIGH,
        status=RequestStatus.OPEN,
    )
    db.add(req)
    db.commit()

    # 1. Overview counts
    overview = get_organization_overview(db, org_id)
    assert overview["organization_admins"] == 1
    assert overview["managers"] == 1
    assert overview["staff"] == 1
    assert overview["residents"] == 1
    assert overview["buildings"] == 1
    assert overview["rooms"] == 1

    # 2. Member listing
    members = list_members(db, org_id)
    assert members["total"] == 4

    # 3. Manager oversight
    mgr_oversight = get_manager_oversight(db, org_id)
    assert len(mgr_oversight) == 1
    assert mgr_oversight[0]["full_name"] == "Manager Mike"

    # 4. Staff monitoring
    staff_monitoring = get_staff_monitoring(db, org_id)
    assert len(staff_monitoring) == 1
    assert staff_monitoring[0]["full_name"] == "Staff Sam"

    # 5. Hierarchy
    b_tree = get_building_hierarchy_with_stats(db, org_id)
    assert len(b_tree) == 1
    assert b_tree[0]["blocks_count"] == 1
    assert b_tree[0]["rooms_count"] == 1
    assert len(b_tree[0]["rooms"]) == 1
    assert b_tree[0]["name"] == "Block A"
    # Nested tree used by the control centre: every room appears exactly once.
    nested_rooms = [
        room
        for block in b_tree[0]["blocks"]
        for floor in block["floors"]
        for room in floor["rooms"]
    ]
    assert [room["id"] for room in nested_rooms] == [b_tree[0]["rooms"][0]["id"]]
    assert "complaints_count" in nested_rooms[0] and "unit_number" in nested_rooms[0]
    assert nested_rooms[0]["complaints_count"] == 1
    assert b_tree[0]["blocks"][0]["floors"][0]["name"] == "First Floor"

    # Rooms on a floor: history and complaints register must not crash.
    history = get_room_detailed_history(db, org_id, rm.id)
    assert history["room"]["floor"] == "Floor 1 (First Floor)"
    assert history["room"]["unit_number"] == "101"
    assert history["complaints_count"] == 1
    register = list_complaints_register(db, org_id, limit=10, offset=0)
    assert register["items"][0]["title"] == "Leaky tap"

    # 6. Reports & Analytics
    analytics = get_repair_analytics(db, org_id)
    assert "total_analyzed" in analytics
    assert "average_active_repair_hours" in analytics
    assert "average_total_resolution_hours" in analytics

    reports = get_organization_reports(db, org_id)
    assert len(reports["building_reports"]) == 1
