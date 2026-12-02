from __future__ import annotations

import hashlib
import io
import logging
import re
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.scopes import Scope, scope_for
from app.db.enums import MANAGEMENT_ROLES, AssetStatus, MembershipRole, MembershipStatus, QRTargetType
from app.db.models import (
    Asset,
    AuditLog,
    Organization,
    OrganizationMembership,
    QRReference,
    Room,
    User,
)
from app.services.private_storage import (
    StorageError,
    readable_path,
    remove_private_file,
    write_private_file,
)


logger = logging.getLogger("harbour.qr")


class QRNotFound(Exception):
    pass


class QRForbidden(Exception):
    pass


class QRConflict(Exception):
    pass


class QRStorageFailure(Exception):
    pass


def _begin_qr_write(
    database: Session,
    organization_id: int,
    target_type: QRTargetType,
    target_id: int,
) -> None:
    if database.get_bind().dialect.name == "sqlite":
        try:
            database.connection().exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            database.rollback()
            raise QRConflict(
                "Another QR code update is in progress. Please retry."
            ) from exc
        return

    resource_model = {
        QRTargetType.ROOM: Room,
        QRTargetType.ASSET: Asset,
    }.get(target_type)
    if resource_model is None:
        raise QRNotFound
    locked_resource_id = database.scalar(
        select(resource_model.id)
        .where(
            resource_model.organization_id == organization_id,
            resource_model.id == target_id,
        )
        .with_for_update()
    )
    if locked_resource_id is None:
        raise QRNotFound


def _manager(
    database: Session, organization_id: int, user: User
) -> Organization:
    row = database.execute(
        select(Organization, OrganizationMembership)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            Organization.is_active.is_(True),
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role.in_(MANAGEMENT_ROLES),
        )
    ).first()
    if row is None:
        raise QRNotFound
    return row[0]


def _manager_scope(database: Session, organization_id: int, user: User) -> Scope:
    """v2 stage 3: the caller's working area (QR codes follow their room)."""
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    return scope_for(database, membership)


def _scoped_room_ids(scope: Scope, organization_id: int):
    return select(Room.id).where(Room.organization_id == organization_id, scope.room_condition())


def _target_in_scope(
    database: Session, scope: Scope, organization_id: int, target_type: QRTargetType, target_id: int
) -> bool:
    if scope.whole_organization:
        return True
    if target_type == QRTargetType.ROOM:
        room = database.get(Room, target_id)
        return room is not None and room.organization_id == organization_id and scope.covers_room(room)
    asset = database.get(Asset, target_id)
    if asset is None or asset.room_id is None:
        return False  # an asset in no room is unlocated: whole-organization only
    return scope.covers_room(database.get(Room, asset.room_id))


def _member(database: Session, organization_id: int, user: User) -> Organization:
    row = database.execute(
        select(Organization, OrganizationMembership)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(
            Organization.id == organization_id,
            Organization.is_active.is_(True),
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    ).first()
    if row is None:
        raise QRNotFound
    return row[0]


def _resource(
    database: Session,
    organization_id: int,
    target_type: QRTargetType,
    target_id: int,
    *,
    active_only: bool = True,
) -> tuple[str, str]:
    if target_type == QRTargetType.ROOM:
        query = select(Room).where(
            Room.organization_id == organization_id, Room.id == target_id
        )
        if active_only:
            query = query.where(Room.is_active.is_(True))
        target = database.scalar(query)
        if target is None:
            raise QRNotFound
        return target.name, target.room_type.value.replace("_", " ").title()
    if target_type == QRTargetType.ASSET:
        query = select(Asset).where(
            Asset.organization_id == organization_id, Asset.id == target_id
        )
        if active_only:
            query = query.where(Asset.asset_status != AssetStatus.RETIRED)
        target = database.scalar(query)
        if target is None:
            raise QRNotFound
        return target.name, target.asset_type.replace("_", " ").title()
    raise QRNotFound


def list_resources(
    database: Session,
    organization_id: int,
    user: User,
    *,
    target_type: QRTargetType | None,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    _manager(database, organization_id, user)
    scope = _manager_scope(database, organization_id, user)
    rows: list[dict[str, object]] = []
    if target_type in {None, QRTargetType.ROOM}:
        rooms = database.scalars(
            select(Room)
            .where(Room.organization_id == organization_id, Room.is_active.is_(True), scope.room_condition())
            .order_by(Room.name, Room.id)
        ).all()
        rows.extend(
            {
                "target_type": QRTargetType.ROOM.value,
                "target_id": room.id,
                "label": room.name,
                "detail": room.room_type.value.replace("_", " ").title(),
                "is_active": True,
            }
            for room in rooms
        )
    if target_type in {None, QRTargetType.ASSET}:
        assets = database.scalars(
            select(Asset)
            .where(
                Asset.organization_id == organization_id,
                Asset.asset_status != AssetStatus.RETIRED,
                true() if scope.whole_organization else Asset.room_id.in_(_scoped_room_ids(scope, organization_id)),
            )
            .order_by(Asset.name, Asset.id)
        ).all()
        rows.extend(
            {
                "target_type": QRTargetType.ASSET.value,
                "target_id": asset.id,
                "label": asset.name,
                "detail": asset.asset_type.replace("_", " ").title(),
                "is_active": asset.asset_status == AssetStatus.ACTIVE,
            }
            for asset in assets
        )
    rows.sort(key=lambda row: (str(row["target_type"]), str(row["label"]).casefold(), int(row["target_id"])))
    total = len(rows)
    return rows[offset : offset + limit], total


def _qr_png(payload: str) -> bytes:
    code = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    code.add_data(payload)
    code.make(fit=True)
    image = code.make_image(fill_color="black", back_color="white")
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _view(
    database: Session,
    reference: QRReference,
) -> dict[str, object]:
    try:
        label, _detail = _resource(
            database,
            reference.organization_id,
            reference.target_type,
            reference.target_id,
            active_only=False,
        )
    except QRNotFound:
        label = "Unavailable resource"
    return {
        "id": reference.id,
        "target_type": reference.target_type.value,
        "target_id": reference.target_id,
        "target_label": label,
        "is_active": reference.is_active,
        "created_at": reference.created_at,
        "revoked_at": reference.revoked_at,
        "image_available": bool(reference.is_active and reference.image_storage_key),
    }


def list_qr_codes(
    database: Session,
    organization_id: int,
    user: User,
    *,
    target_type: QRTargetType | None,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    _manager(database, organization_id, user)
    scope = _manager_scope(database, organization_id, user)
    filters = [QRReference.organization_id == organization_id]
    if not scope.whole_organization:
        scoped_rooms = _scoped_room_ids(scope, organization_id)
        filters.append(
            or_(
                and_(QRReference.target_type == QRTargetType.ROOM, QRReference.target_id.in_(scoped_rooms)),
                and_(
                    QRReference.target_type == QRTargetType.ASSET,
                    QRReference.target_id.in_(select(Asset.id).where(Asset.room_id.in_(scoped_rooms))),
                ),
            )
        )
    if target_type is not None:
        filters.append(QRReference.target_type == target_type)
    total = int(database.scalar(select(func.count(QRReference.id)).where(*filters)) or 0)
    rows = database.scalars(
        select(QRReference)
        .where(*filters)
        .order_by(QRReference.created_at.desc(), QRReference.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_view(database, row) for row in rows], total


def create_qr_code(
    database: Session,
    organization_id: int,
    user: User,
    target_type: QRTargetType,
    target_id: int,
) -> QRReference:
    _begin_qr_write(database, organization_id, target_type, target_id)
    _manager(database, organization_id, user)
    _resource(database, organization_id, target_type, target_id)
    if not _target_in_scope(database, _manager_scope(database, organization_id, user), organization_id, target_type, target_id):
        raise QRNotFound
    active_code = database.scalar(
        select(QRReference.id).where(
            QRReference.organization_id == organization_id,
            QRReference.target_type == target_type,
            QRReference.target_id == target_id,
            QRReference.is_active.is_(True),
        )
    )
    if active_code is not None:
        raise QRConflict

    opaque_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(opaque_token.encode("ascii")).hexdigest()
    image_key = f"qr/{organization_id}/{uuid.uuid4().hex}.png"
    destination = f"{settings.public_app_base_url}/qr/{opaque_token}"
    image_bytes = _qr_png(destination)
    reference = QRReference(
        organization_id=organization_id,
        target_type=target_type,
        target_id=target_id,
        token_hash=token_hash,
        created_by_user_id=user.id,
        image_storage_key=image_key,
    )
    database.add(reference)
    image_written = False
    try:
        database.flush()
        database.add(
            AuditLog(
                organization_id=organization_id,
                actor_user_id=user.id,
                action="QR_CODE_GENERATED",
                entity_type="QR_REFERENCE",
                entity_id=str(reference.id),
                details={
                    "target_type": target_type.value,
                    "target_id": target_id,
                },
            )
        )
        write_private_file(image_key, image_bytes)
        image_written = True
        database.commit()
        database.refresh(reference)
        reference.public_url = destination  # request-local, not stored
        return reference
    except IntegrityError as exc:
        database.rollback()
        if image_written:
            try:
                remove_private_file(image_key)
            except StorageError:
                logger.warning("Failed to clean up a QR image after a database conflict")
        raise QRConflict from exc
    except Exception as exc:
        database.rollback()
        if image_written:
            try:
                remove_private_file(image_key)
            except StorageError:
                logger.warning("Failed to clean up a QR image after generation failed")
        if isinstance(exc, (OSError, StorageError)):
            raise QRStorageFailure from exc
        logger.exception(
            "QR code creation failed for organization %s target %s/%s",
            organization_id,
            target_type.value,
            target_id,
        )
        raise QRStorageFailure from exc


def get_qr_image(
    database: Session,
    organization_id: int,
    qr_id: int,
    user: User,
) -> Path:
    _manager(database, organization_id, user)
    reference = database.scalar(
        select(QRReference).where(
            QRReference.organization_id == organization_id,
            QRReference.id == qr_id,
            QRReference.is_active.is_(True),
        )
    )
    if reference is None or not reference.image_storage_key:
        raise QRNotFound
    _resource(database, organization_id, reference.target_type, reference.target_id)
    if not _target_in_scope(database, _manager_scope(database, organization_id, user), organization_id, reference.target_type, reference.target_id):
        raise QRNotFound
    try:
        image_path = readable_path(reference.image_storage_key)
    except StorageError as exc:
        raise QRNotFound from exc
    if not image_path.is_file():
        raise QRNotFound
    return image_path


def revoke_qr_code(
    database: Session,
    organization_id: int,
    qr_id: int,
    user: User,
) -> QRReference:
    _manager(database, organization_id, user)
    reference = database.scalar(
        select(QRReference).where(
            QRReference.organization_id == organization_id,
            QRReference.id == qr_id,
            QRReference.is_active.is_(True),
        )
    )
    if reference is None:
        raise QRNotFound
    if not _target_in_scope(database, _manager_scope(database, organization_id, user), organization_id, reference.target_type, reference.target_id):
        raise QRNotFound
    previous_key = reference.image_storage_key
    reference.is_active = False
    reference.revoked_at = datetime.now(UTC)
    reference.image_storage_key = None
    database.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=user.id,
            action="QR_CODE_REVOKED",
            entity_type="QR_REFERENCE",
            entity_id=str(reference.id),
            details={
                "target_type": reference.target_type.value,
                "target_id": reference.target_id,
            },
        )
    )
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise QRConflict from exc
    database.refresh(reference)
    if previous_key:
        try:
            remove_private_file(previous_key)
        except StorageError:
            logger.warning(
                "Revoked QR image cleanup failed for organization %s code %s",
                organization_id,
                qr_id,
            )
    return reference


def resolve_qr_code(
    database: Session, opaque_token: str, user: User
) -> dict[str, object]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", opaque_token):
        raise QRNotFound
    token_hash = hashlib.sha256(opaque_token.encode("ascii")).hexdigest()
    reference = database.scalar(
        select(QRReference).where(
            QRReference.token_hash == token_hash,
            QRReference.is_active.is_(True),
        )
    )
    if reference is None:
        raise QRNotFound
    organization = _member(database, reference.organization_id, user)
    label, detail = _resource(
        database,
        reference.organization_id,
        reference.target_type,
        reference.target_id,
    )
    return {
        "organization_id": organization.id,
        "organization_name": organization.name,
        "target_type": reference.target_type.value,
        "target_id": reference.target_id,
        "label": label,
        "detail": detail,
    }
