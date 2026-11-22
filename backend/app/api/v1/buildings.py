"""API router for WP1 building hierarchy.

Prefix: /api/v1/organizations/{organization_id}/buildings
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.buildings import (
    BlockCreateRequest,
    BlockPatchRequest,
    BlockResponse,
    BuildingCreateRequest,
    BuildingPatchRequest,
    BuildingResponse,
    BuildingSummary,
    BuildingTree,
    FloorCreateRequest,
    FloorPatchRequest,
    FloorResponse,
)
from app.services.buildings import (
    BuildingConflict,
    BuildingForbidden,
    BuildingNotFound,
    create_block,
    create_building,
    create_floor,
    get_block,
    get_building,
    get_building_tree,
    get_floor,
    list_blocks,
    list_buildings,
    list_floors,
    update_block,
    update_building,
    update_floor,
)


router = APIRouter()


def _handle(exc: Exception) -> None:
    if isinstance(exc, BuildingNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Building resource not found or not accessible",
        ) from None
    if isinstance(exc, BuildingForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(exc, BuildingConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A building resource with that identifier already exists",
        ) from None
    raise exc


# ── Buildings ──────────────────────────────────────────────────────────────────

@router.get(
    "/{organization_id}/buildings",
    response_model=list[BuildingSummary],
    summary="List buildings",
)
def list_buildings_route(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BuildingSummary]:
    try:
        return list_buildings(db, organization_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.post(
    "/{organization_id}/buildings",
    response_model=BuildingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create building",
)
def create_building_route(
    organization_id: int,
    request: BuildingCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BuildingResponse:
    try:
        return create_building(db, organization_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.get(
    "/{organization_id}/buildings/{building_id}",
    response_model=BuildingResponse,
    summary="Get building detail",
)
def get_building_route(
    organization_id: int,
    building_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BuildingResponse:
    try:
        return get_building(db, organization_id, building_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.get(
    "/{organization_id}/buildings/{building_id}/tree",
    response_model=BuildingTree,
    summary="Get full building hierarchy tree",
)
def get_building_tree_route(
    organization_id: int,
    building_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BuildingTree:
    try:
        return get_building_tree(db, organization_id, building_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.patch(
    "/{organization_id}/buildings/{building_id}",
    response_model=BuildingResponse,
    summary="Update building",
)
def update_building_route(
    organization_id: int,
    building_id: int,
    request: BuildingPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BuildingResponse:
    if not request.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    try:
        return update_building(db, organization_id, building_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


# ── Blocks ─────────────────────────────────────────────────────────────────────

@router.get(
    "/{organization_id}/buildings/{building_id}/blocks",
    response_model=list[BlockResponse],
    summary="List blocks in a building",
)
def list_blocks_route(
    organization_id: int,
    building_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BlockResponse]:
    try:
        return list_blocks(db, organization_id, building_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.post(
    "/{organization_id}/buildings/{building_id}/blocks",
    response_model=BlockResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create block in a building",
)
def create_block_route(
    organization_id: int,
    building_id: int,
    request: BlockCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BlockResponse:
    try:
        return create_block(db, organization_id, building_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.get(
    "/{organization_id}/buildings/{building_id}/blocks/{block_id}",
    response_model=BlockResponse,
    summary="Get block detail",
)
def get_block_route(
    organization_id: int,
    building_id: int,
    block_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BlockResponse:
    try:
        return get_block(db, organization_id, building_id, block_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.patch(
    "/{organization_id}/buildings/{building_id}/blocks/{block_id}",
    response_model=BlockResponse,
    summary="Update block",
)
def update_block_route(
    organization_id: int,
    building_id: int,
    block_id: int,
    request: BlockPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BlockResponse:
    if not request.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    try:
        return update_block(db, organization_id, building_id, block_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


# ── Floors ─────────────────────────────────────────────────────────────────────

@router.get(
    "/{organization_id}/buildings/{building_id}/floors",
    response_model=list[FloorResponse],
    summary="List floors in a building",
)
def list_floors_route(
    organization_id: int,
    building_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FloorResponse]:
    try:
        return list_floors(db, organization_id, building_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.post(
    "/{organization_id}/buildings/{building_id}/floors",
    response_model=FloorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create floor in a building",
)
def create_floor_route(
    organization_id: int,
    building_id: int,
    request: FloorCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FloorResponse:
    try:
        return create_floor(db, organization_id, building_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.get(
    "/{organization_id}/buildings/{building_id}/floors/{floor_id}",
    response_model=FloorResponse,
    summary="Get floor detail",
)
def get_floor_route(
    organization_id: int,
    building_id: int,
    floor_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FloorResponse:
    try:
        return get_floor(db, organization_id, building_id, floor_id, current_user)
    except (BuildingNotFound, BuildingForbidden) as exc:
        _handle(exc)
        raise AssertionError("unreachable")


@router.patch(
    "/{organization_id}/buildings/{building_id}/floors/{floor_id}",
    response_model=FloorResponse,
    summary="Update floor",
)
def update_floor_route(
    organization_id: int,
    building_id: int,
    floor_id: int,
    request: FloorPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FloorResponse:
    if not request.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    try:
        return update_floor(db, organization_id, building_id, floor_id, request, current_user)
    except (BuildingNotFound, BuildingForbidden, BuildingConflict) as exc:
        _handle(exc)
        raise AssertionError("unreachable")

