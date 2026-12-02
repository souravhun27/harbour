from __future__ import annotations

import hashlib
import logging
import os
import re
import unicodedata
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.enums import MANAGEMENT_ROLES, MembershipRole, MembershipStatus, RequestStatus
from app.db.models import (
    AuditLog,
    FileMetadata,
    MaintenanceRequest,
    Organization,
    OrganizationMembership,
    User,
)
from app.services import maintenance
from app.services.private_storage import (
    StorageError,
    ensure_private_parent,
    keep_database_copy,
    readable_path,
    remove_private_file,
    storage_path,
)


logger = logging.getLogger("harbour.attachments")

FILE_RESOURCE_TYPE = "MAINTENANCE_REQUEST"
_ALLOWED_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}
_SAFE_NAME_CHARACTERS = re.compile(r"[^\w .()\-+,@#\[\]]", re.UNICODE)


class AttachmentNotFound(Exception):
    pass


class AttachmentForbidden(Exception):
    pass


class AttachmentConflict(Exception):
    pass


class AttachmentInvalid(Exception):
    pass


class AttachmentTooLarge(Exception):
    pass


class AttachmentStorageFailure(Exception):
    pass


def _begin_upload_write(
    database: Session, organization_id: int, request_id: int
) -> None:
    if database.get_bind().dialect.name == "sqlite":
        try:
            database.connection().exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            database.rollback()
            raise AttachmentConflict(
                "Another attachment update is in progress. Please retry."
            ) from exc
    else:
        locked_request_id = database.scalar(
            select(MaintenanceRequest.id)
            .where(
                MaintenanceRequest.organization_id == organization_id,
                MaintenanceRequest.id == request_id,
            )
            .with_for_update()
        )
        if locked_request_id is None:
            raise AttachmentNotFound


def _request_for_user(
    database: Session, organization_id: int, request_id: int, user: User
) -> tuple[MaintenanceRequest, OrganizationMembership]:
    try:
        request = maintenance.get_request(database, organization_id, request_id, user)
    except (maintenance.MaintenanceNotFound, maintenance.MaintenanceForbidden) as exc:
        raise AttachmentNotFound from exc

    membership = database.scalar(
        select(OrganizationMembership)
        .join(Organization)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
        )
    )
    if membership is None:
        raise AttachmentNotFound
    return request, membership


def _can_upload(
    database: Session,
    request: MaintenanceRequest,
    user: User,
    membership: OrganizationMembership,
) -> bool:
    if request.status in {RequestStatus.COMPLETED, RequestStatus.CANCELLED}:
        return False
    if membership.role in MANAGEMENT_ROLES:
        return True
    if membership.role == MembershipRole.RESIDENT:
        return request.created_by == user.id and request.status == RequestStatus.OPEN
    if membership.role == MembershipRole.STAFF:
        from app.db.models import MaintenanceAssignment

        return (
            database.scalar(
                select(MaintenanceAssignment.id).where(
                    MaintenanceAssignment.organization_id == request.organization_id,
                    MaintenanceAssignment.maintenance_request_id == request.id,
                    MaintenanceAssignment.assigned_staff_membership_id == membership.id,
                    MaintenanceAssignment.ended_at.is_(None),
                )
            )
            is not None
        )
    return False


def _safe_filename(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    normalized = unicodedata.normalize("NFKC", raw)
    normalized = "".join(char for char in normalized if char.isprintable())
    normalized = _SAFE_NAME_CHARACTERS.sub("_", normalized).strip(" .")
    return normalized[:255]


def _detected_mime(header: bytes) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(header) >= 12 and header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _store_upload(
    source: BinaryIO, storage_key: str, filename: str
) -> tuple[int, str, str]:
    created = False
    try:
        target = ensure_private_parent(storage_key)
        digest = hashlib.sha256()
        size = 0
        header = bytearray()
        maximum = settings.max_upload_file_bytes
        with target.open("xb") as destination:
            created = True
            while chunk := source.read(64 * 1024):
                size += len(chunk)
                if size > maximum:
                    raise AttachmentTooLarge
                if len(header) < 16:
                    header.extend(chunk[: 16 - len(header)])
                digest.update(chunk)
                destination.write(chunk)
            destination.flush()
        if size == 0:
            raise AttachmentInvalid("Empty files are not allowed")

        detected = _detected_mime(bytes(header))
        extension = Path(filename).suffix.casefold()
        if detected is None or detected not in _ALLOWED_EXTENSIONS.values():
            raise AttachmentInvalid("This file type is not supported")
        if _ALLOWED_EXTENSIONS.get(extension) != detected:
            raise AttachmentInvalid("The filename extension does not match the file contents")
        if os.name != "nt":
            target.chmod(0o600)
            target.parent.chmod(0o700)
        keep_database_copy(storage_key)
        return size, detected, digest.hexdigest()
    except (AttachmentInvalid, AttachmentTooLarge):
        if created:
            target = storage_path(storage_key)
            target.unlink(missing_ok=True)
        raise
    except (OSError, StorageError) as exc:
        try:
            if created:
                target = storage_path(storage_key)
                target.unlink(missing_ok=True)
        except (OSError, StorageError):
            logger.warning("Failed to clean up an incomplete private upload")
        raise AttachmentStorageFailure from exc


def list_attachments(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[FileMetadata], int]:
    _request_for_user(database, organization_id, request_id, user)
    filters = (
        FileMetadata.organization_id == organization_id,
        FileMetadata.resource_type == FILE_RESOURCE_TYPE,
        FileMetadata.resource_id == request_id,
    )
    total = int(
        database.scalar(select(func.count(FileMetadata.id)).where(*filters)) or 0
    )
    rows = database.scalars(
        select(FileMetadata)
        .where(*filters)
        .order_by(FileMetadata.created_at.desc(), FileMetadata.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), total


def upload_attachment(
    database: Session,
    organization_id: int,
    request_id: int,
    user: User,
    *,
    filename: str | None,
    source: BinaryIO,
) -> FileMetadata:
    _begin_upload_write(database, organization_id, request_id)
    request, membership = _request_for_user(database, organization_id, request_id, user)
    if not _can_upload(database, request, user, membership):
        raise AttachmentForbidden

    safe_filename = _safe_filename(filename)
    if not safe_filename or Path(safe_filename).suffix.casefold() not in _ALLOWED_EXTENSIONS:
        raise AttachmentInvalid("Choose a JPEG, PNG, WebP, or PDF file")

    count = int(
        database.scalar(
            select(func.count(FileMetadata.id)).where(
                FileMetadata.organization_id == organization_id,
                FileMetadata.resource_type == FILE_RESOURCE_TYPE,
                FileMetadata.resource_id == request_id,
            )
        )
        or 0
    )
    if count >= settings.max_attachments_per_request:
        raise AttachmentConflict("This request has reached its attachment limit")

    storage_key = f"attachments/{organization_id}/{uuid.uuid4().hex}.bin"
    metadata = FileMetadata(
        organization_id=organization_id,
        uploaded_by_user_id=user.id,
        storage_key=storage_key,
        original_filename=safe_filename,
        mime_type="application/octet-stream",
        size_bytes=0,
        resource_type=FILE_RESOURCE_TYPE,
        resource_id=request_id,
    )
    try:
        database.add(metadata)
        database.flush()
    except IntegrityError as exc:
        database.rollback()
        raise AttachmentConflict from exc

    stored_file = False
    try:
        size, detected_mime, digest = _store_upload(source, storage_key, safe_filename)
        stored_file = True
        duplicate = database.scalar(
            select(FileMetadata.id).where(
                FileMetadata.organization_id == organization_id,
                FileMetadata.resource_type == FILE_RESOURCE_TYPE,
                FileMetadata.resource_id == request_id,
                FileMetadata.checksum_sha256 == digest,
                FileMetadata.id != metadata.id,
            )
        )
        if duplicate is not None:
            raise AttachmentConflict("This file is already attached to the request")

        metadata.mime_type = detected_mime
        metadata.size_bytes = size
        metadata.checksum_sha256 = digest
        database.add(
            AuditLog(
                organization_id=organization_id,
                actor_user_id=user.id,
                action="FILE_UPLOADED",
                entity_type="FILE_METADATA",
                entity_id=str(metadata.id),
                details={
                    "maintenance_request_id": request_id,
                    "mime_type": detected_mime,
                    "size_bytes": size,
                },
            )
        )
        database.commit()
        database.refresh(metadata)
        return metadata
    except (AttachmentInvalid, AttachmentTooLarge, AttachmentConflict):
        database.rollback()
        if stored_file:
            try:
                remove_private_file(storage_key)
            except StorageError:
                logger.warning("Failed to clean up a rejected private upload")
        raise
    except IntegrityError as exc:
        database.rollback()
        if stored_file:
            try:
                remove_private_file(storage_key)
            except StorageError:
                logger.warning("Failed to clean up a duplicate private upload")
        raise AttachmentConflict("This file is already attached to the request") from exc
    except Exception as exc:
        database.rollback()
        if stored_file:
            try:
                remove_private_file(storage_key)
            except StorageError:
                logger.warning("Failed to clean up a private upload after a database error")
        if isinstance(exc, (OSError, StorageError)):
            raise AttachmentStorageFailure from exc
        logger.exception(
            "Maintenance attachment transaction failed for organization %s request %s",
            organization_id,
            request_id,
        )
        raise AttachmentStorageFailure from exc


def get_attachment(
    database: Session,
    organization_id: int,
    file_id: int,
    user: User,
) -> tuple[FileMetadata, Path]:
    metadata = database.scalar(
        select(FileMetadata).where(
            FileMetadata.id == file_id,
            FileMetadata.organization_id == organization_id,
            FileMetadata.resource_type == FILE_RESOURCE_TYPE,
            FileMetadata.resource_id.is_not(None),
        )
    )
    if metadata is None or metadata.resource_id is None:
        raise AttachmentNotFound
    _request_for_user(database, organization_id, metadata.resource_id, user)
    try:
        path = readable_path(metadata.storage_key)
    except StorageError as exc:
        raise AttachmentNotFound from exc
    if not path.is_file():
        raise AttachmentNotFound
    return metadata, path


def attachment_view(metadata: FileMetadata) -> dict[str, object]:
    return {
        "id": metadata.id,
        "original_filename": metadata.original_filename,
        "mime_type": metadata.mime_type,
        "size_bytes": metadata.size_bytes,
        "uploaded_by_name": (
            metadata.uploaded_by.full_name
            if metadata.uploaded_by is not None
            else "Public reporter (via QR)"
        ),
        "created_at": metadata.created_at,
        "content_url": (
            f"/api/v1/organizations/{metadata.organization_id}/files/{metadata.id}/content"
        ),
    }
