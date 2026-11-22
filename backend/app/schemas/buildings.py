from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Building ───────────────────────────────────────────────────────────────────

class BuildingCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    address: str | None = Field(default=None, max_length=400)
    description: str | None = None


class BuildingPatchRequest(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    address: str | None = None
    description: str | None = None
    is_active: bool | None = None


class BuildingResponse(BaseModel):
    id: int
    organization_id: int
    name: str
    code: str | None
    address: str | None
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BuildingSummary(BaseModel):
    """Lightweight building card for list views."""
    id: int
    organization_id: int
    name: str
    code: str | None
    address: str | None
    is_active: bool
    block_count: int
    floor_count: int
    room_count: int
    created_at: datetime
    updated_at: datetime


# ── Block ──────────────────────────────────────────────────────────────────────

class BlockCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = None


class BlockPatchRequest(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = None
    is_active: bool | None = None


class BlockResponse(BaseModel):
    id: int
    organization_id: int
    building_id: int
    name: str
    code: str | None
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ── Floor ──────────────────────────────────────────────────────────────────────

class FloorCreateRequest(StrictRequest):
    floor_number: int = Field(..., description="Integer floor number (negative allowed for basements)")
    floor_label: str | None = Field(default=None, max_length=80)
    block_id: int | None = None


class FloorPatchRequest(StrictRequest):
    floor_number: int | None = None
    floor_label: str | None = Field(default=None, max_length=80)
    block_id: int | None = None
    is_active: bool | None = None


class FloorResponse(BaseModel):
    id: int
    organization_id: int
    building_id: int
    block_id: int | None
    floor_number: int
    floor_label: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ── Room with hierarchy path ───────────────────────────────────────────────────

class RoomHierarchyPath(BaseModel):
    """Path from building down to floor for display purposes."""
    building_id: int | None
    building_name: str | None
    block_id: int | None
    block_name: str | None
    floor_id: int | None
    floor_number: int | None
    floor_label: str | None


class RoomWithPath(BaseModel):
    """Room with hierarchy path — used by the building detail view."""
    id: int
    name: str
    room_type: str
    capacity: int | None
    is_bookable: bool
    is_active: bool
    hierarchy: RoomHierarchyPath


# ── Building tree (nested) ─────────────────────────────────────────────────────

class FloorNode(BaseModel):
    floor: FloorResponse
    rooms: list[RoomWithPath]


class BlockNode(BaseModel):
    block: BlockResponse
    floors: list[FloorNode]
    # rooms not under a floor but under this block
    rooms: list[RoomWithPath]


class BuildingTree(BaseModel):
    building: BuildingResponse
    blocks: list[BlockNode]
    # floors not under any block
    floors: list[FloorNode]
    # rooms not under any block or floor
    rooms: list[RoomWithPath]

