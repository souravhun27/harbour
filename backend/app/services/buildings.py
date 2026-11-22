"""Service layer for WP1 building hierarchy.

All public functions enforce organization-level tenant isolation.
Manager role is required for write operations; any active member may read.
"""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.scopes import scope_for
from app.db.enums import MANAGEMENT_ROLES, MembershipRole, MembershipStatus
from app.db.models import Block, Building, Floor, Organization, OrganizationMembership, Room, User
from app.schemas.buildings import (
    BlockCreateRequest,
    BlockNode,
    BlockPatchRequest,
    BlockResponse,
    BuildingCreateRequest,
    BuildingPatchRequest,
    BuildingResponse,
    BuildingSummary,
    BuildingTree,
    FloorCreateRequest,
    FloorNode,
    FloorPatchRequest,
    FloorResponse,
    RoomHierarchyPath,
    RoomWithPath,
)


# ── Domain exceptions ──────────────────────────────────────────────────────────

class BuildingNotFound(Exception):
    pass


class BuildingForbidden(Exception):
    pass


class BuildingConflict(Exception):
    pass


# ── Helpers ────────────────────────────────────────────────────────────────────

def _get_active_membership(
    db: Session,
    user: User,
    organization_id: int,
    *,
    manager_required: bool = False,
) -> OrganizationMembership:
    """Return the user's active membership in the org, or raise."""
    allowed = list(MANAGEMENT_ROLES) if manager_required else [
        *MANAGEMENT_ROLES, MembershipRole.STAFF, MembershipRole.RESIDENT
    ]
    membership = db.scalar(
        select(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
            OrganizationMembership.role.in_(allowed),
        )
    )
    if membership is None:
        if manager_required:
            raise BuildingForbidden
        raise BuildingNotFound
    return membership


def _require_structure_scope(
    db: Session, membership: OrganizationMembership, building_id: int | None
) -> None:
    """v2 stage 3: only people whose area covers a whole building may change its
    structure; adding a new building needs the whole organization."""
    scope = scope_for(db, membership)
    if scope.whole_organization:
        return
    if building_id is None or building_id not in scope.building_ids:
        raise BuildingForbidden


def _require_building(
    db: Session, organization_id: int, building_id: int
) -> Building:
    building = db.scalar(
        select(Building).where(
            Building.id == building_id,
            Building.organization_id == organization_id,
        )
    )
    if building is None:
        raise BuildingNotFound
    return building


def _require_block(
    db: Session, organization_id: int, building_id: int, block_id: int
) -> Block:
    block = db.scalar(
        select(Block).where(
            Block.id == block_id,
            Block.building_id == building_id,
            Block.organization_id == organization_id,
        )
    )
    if block is None:
        raise BuildingNotFound
    return block


def _require_floor(
    db: Session, organization_id: int, building_id: int, floor_id: int
) -> Floor:
    floor = db.scalar(
        select(Floor).where(
            Floor.id == floor_id,
            Floor.building_id == building_id,
            Floor.organization_id == organization_id,
        )
    )
    if floor is None:
        raise BuildingNotFound
    return floor


def _building_response(b: Building) -> BuildingResponse:
    return BuildingResponse(
        id=b.id,
        organization_id=b.organization_id,
        name=b.name,
        code=b.code,
        address=b.address,
        description=b.description,
        is_active=b.is_active,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


def _block_response(b: Block) -> BlockResponse:
    return BlockResponse(
        id=b.id,
        organization_id=b.organization_id,
        building_id=b.building_id,
        name=b.name,
        code=b.code,
        description=b.description,
        is_active=b.is_active,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


def _floor_response(f: Floor) -> FloorResponse:
    return FloorResponse(
        id=f.id,
        organization_id=f.organization_id,
        building_id=f.building_id,
        block_id=f.block_id,
        floor_number=f.floor_number,
        floor_label=f.floor_label,
        is_active=f.is_active,
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


def _room_with_path(room: Room, buildings: dict, blocks: dict, floors: dict) -> RoomWithPath:
    b = buildings.get(room.building_id)
    bl = blocks.get(room.block_id)
    fl = floors.get(room.floor_id)
    return RoomWithPath(
        id=room.id,
        name=room.name,
        room_type=room.room_type.value if hasattr(room.room_type, "value") else str(room.room_type),
        capacity=room.capacity,
        is_bookable=room.is_bookable,
        is_active=room.is_active,
        hierarchy=RoomHierarchyPath(
            building_id=b.id if b else None,
            building_name=b.name if b else None,
            block_id=bl.id if bl else None,
            block_name=bl.name if bl else None,
            floor_id=fl.id if fl else None,
            floor_number=fl.floor_number if fl else None,
            floor_label=fl.floor_label if fl else None,
        ),
    )


# ── Buildings ──────────────────────────────────────────────────────────────────

def list_buildings(db: Session, organization_id: int, user: User) -> list[BuildingSummary]:
    _get_active_membership(db, user, organization_id)
    buildings = db.scalars(
        select(Building)
        .where(Building.organization_id == organization_id)
        .order_by(Building.name)
    ).all()

    summaries: list[BuildingSummary] = []
    for b in buildings:
        block_count = db.scalar(
            select(func.count(Block.id)).where(Block.building_id == b.id)
        ) or 0
        floor_count = db.scalar(
            select(func.count(Floor.id)).where(Floor.building_id == b.id)
        ) or 0
        room_count = db.scalar(
            select(func.count(Room.id)).where(Room.building_id == b.id)
        ) or 0
        summaries.append(BuildingSummary(
            id=b.id,
            organization_id=b.organization_id,
            name=b.name,
            code=b.code,
            address=b.address,
            is_active=b.is_active,
            block_count=block_count,
            floor_count=floor_count,
            room_count=room_count,
            created_at=b.created_at,
            updated_at=b.updated_at,
        ))
    return summaries


def get_building(
    db: Session, organization_id: int, building_id: int, user: User
) -> BuildingResponse:
    _get_active_membership(db, user, organization_id)
    return _building_response(_require_building(db, organization_id, building_id))


def create_building(
    db: Session, organization_id: int, data: BuildingCreateRequest, user: User
) -> BuildingResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    _require_structure_scope(db, membership, None)
    building = Building(
        organization_id=organization_id,
        name=data.name.strip(),
        code=data.code.strip() if data.code else None,
        address=data.address.strip() if data.address else None,
        description=data.description,
    )
    db.add(building)
    try:
        db.commit()
        db.refresh(building)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _building_response(building)


def update_building(
    db: Session,
    organization_id: int,
    building_id: int,
    data: BuildingPatchRequest,
    user: User,
) -> BuildingResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    building = _require_building(db, organization_id, building_id)
    _require_structure_scope(db, membership, building_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise ValueError("No fields provided")
    for field, value in updates.items():
        setattr(building, field, value)
    try:
        db.commit()
        db.refresh(building)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _building_response(building)


# ── Blocks ─────────────────────────────────────────────────────────────────────

def list_blocks(
    db: Session, organization_id: int, building_id: int, user: User
) -> list[BlockResponse]:
    _get_active_membership(db, user, organization_id)
    _require_building(db, organization_id, building_id)
    blocks = db.scalars(
        select(Block)
        .where(Block.building_id == building_id, Block.organization_id == organization_id)
        .order_by(Block.name)
    ).all()
    return [_block_response(b) for b in blocks]


def get_block(
    db: Session, organization_id: int, building_id: int, block_id: int, user: User
) -> BlockResponse:
    _get_active_membership(db, user, organization_id)
    return _block_response(_require_block(db, organization_id, building_id, block_id))


def create_block(
    db: Session,
    organization_id: int,
    building_id: int,
    data: BlockCreateRequest,
    user: User,
) -> BlockResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    _require_building(db, organization_id, building_id)
    _require_structure_scope(db, membership, building_id)
    block = Block(
        organization_id=organization_id,
        building_id=building_id,
        name=data.name.strip(),
        code=data.code.strip() if data.code else None,
        description=data.description,
    )
    db.add(block)
    try:
        db.commit()
        db.refresh(block)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _block_response(block)


def update_block(
    db: Session,
    organization_id: int,
    building_id: int,
    block_id: int,
    data: BlockPatchRequest,
    user: User,
) -> BlockResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    block = _require_block(db, organization_id, building_id, block_id)
    _require_structure_scope(db, membership, building_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise ValueError("No fields provided")
    for field, value in updates.items():
        setattr(block, field, value)
    try:
        db.commit()
        db.refresh(block)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _block_response(block)


# ── Floors ─────────────────────────────────────────────────────────────────────

def list_floors(
    db: Session, organization_id: int, building_id: int, user: User
) -> list[FloorResponse]:
    _get_active_membership(db, user, organization_id)
    _require_building(db, organization_id, building_id)
    floors = db.scalars(
        select(Floor)
        .where(Floor.building_id == building_id, Floor.organization_id == organization_id)
        .order_by(Floor.floor_number)
    ).all()
    return [_floor_response(f) for f in floors]


def get_floor(
    db: Session, organization_id: int, building_id: int, floor_id: int, user: User
) -> FloorResponse:
    _get_active_membership(db, user, organization_id)
    return _floor_response(_require_floor(db, organization_id, building_id, floor_id))


def create_floor(
    db: Session,
    organization_id: int,
    building_id: int,
    data: FloorCreateRequest,
    user: User,
) -> FloorResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    _require_building(db, organization_id, building_id)
    _require_structure_scope(db, membership, building_id)
    # Validate block belongs to same building if provided
    if data.block_id is not None:
        _require_block(db, organization_id, building_id, data.block_id)
    # Check for duplicate floor in same building and block scope
    existing_floor = db.scalar(
        select(Floor).where(
            Floor.building_id == building_id,
            Floor.block_id == data.block_id,
            Floor.floor_number == data.floor_number,
        )
    )
    if existing_floor is not None:
        raise BuildingConflict
    floor = Floor(
        organization_id=organization_id,
        building_id=building_id,
        block_id=data.block_id,
        floor_number=data.floor_number,
        floor_label=data.floor_label,
    )
    db.add(floor)
    try:
        db.commit()
        db.refresh(floor)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _floor_response(floor)


def update_floor(
    db: Session,
    organization_id: int,
    building_id: int,
    floor_id: int,
    data: FloorPatchRequest,
    user: User,
) -> FloorResponse:
    membership = _get_active_membership(db, user, organization_id, manager_required=True)
    floor = _require_floor(db, organization_id, building_id, floor_id)
    _require_structure_scope(db, membership, building_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise ValueError("No fields provided")
    if "block_id" in updates and updates["block_id"] is not None:
        _require_block(db, organization_id, building_id, updates["block_id"])
    for field, value in updates.items():
        setattr(floor, field, value)
    try:
        db.commit()
        db.refresh(floor)
    except IntegrityError:
        db.rollback()
        raise BuildingConflict
    return _floor_response(floor)


# ── Building tree ──────────────────────────────────────────────────────────────

def get_building_tree(
    db: Session, organization_id: int, building_id: int, user: User
) -> BuildingTree:
    _get_active_membership(db, user, organization_id)
    building = _require_building(db, organization_id, building_id)

    blocks = db.scalars(
        select(Block)
        .where(Block.building_id == building_id, Block.organization_id == organization_id)
        .order_by(Block.name)
    ).all()
    floors = db.scalars(
        select(Floor)
        .where(Floor.building_id == building_id, Floor.organization_id == organization_id)
        .order_by(Floor.floor_number)
    ).all()
    rooms = db.scalars(
        select(Room)
        .where(Room.building_id == building_id, Room.organization_id == organization_id)
        .order_by(Room.name)
    ).all()

    # Index for fast lookup
    buildings_map = {building.id: building}
    blocks_map = {b.id: b for b in blocks}
    floors_map = {f.id: f for f in floors}

    def make_room(r: Room) -> RoomWithPath:
        return _room_with_path(r, buildings_map, blocks_map, floors_map)

    # Build floor nodes (rooms under each floor)
    def make_floor_node(f: Floor) -> FloorNode:
        floor_rooms = [make_room(r) for r in rooms if r.floor_id == f.id]
        return FloorNode(floor=_floor_response(f), rooms=floor_rooms)

    # Build block nodes
    block_nodes: list[BlockNode] = []
    for b in blocks:
        block_floors = [f for f in floors if f.block_id == b.id]
        block_floor_nodes = [make_floor_node(f) for f in block_floors]
        block_rooms = [
            make_room(r)
            for r in rooms
            if r.block_id == b.id and r.floor_id is None
        ]
        block_nodes.append(BlockNode(
            block=_block_response(b),
            floors=block_floor_nodes,
            rooms=block_rooms,
        ))

    # Unblocked floors
    unblocked_floors = [f for f in floors if f.block_id is None]
    floor_nodes = [make_floor_node(f) for f in unblocked_floors]

    # Rooms not attached to any block or floor
    free_rooms = [
        make_room(r)
        for r in rooms
        if r.block_id is None and r.floor_id is None
    ]

    return BuildingTree(
        building=_building_response(building),
        blocks=block_nodes,
        floors=floor_nodes,
        rooms=free_rooms,
    )

