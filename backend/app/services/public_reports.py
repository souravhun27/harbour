"""Public (no-account) maintenance reports submitted by scanning a room QR code.

Anyone holding a printed QR code can report a problem with that room or asset.
The report lands in the organization's maintenance queue as an OPEN request with
``source = PUBLIC_QR`` and no creating account; managers and organization admins
are notified. Abuse is limited by the unguessable QR token, rate limits applied
in the API layer, a honeypot field and strict input validation.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import (
    MANAGEMENT_ROLES,
    AssetStatus,
    MembershipStatus,
    Priority,
    QRTargetType,
    RequestSource,
    RequestStatus,
)
from app.db.models import (
    Asset,
    FileMetadata,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Organization,
    OrganizationMembership,
    QRReference,
    Room,
    User,
)
from app.services.announcements import _add_notification
from app.services.maintenance_attachments import (
    AttachmentInvalid,
    _safe_filename,
    _store_upload,
)
from app.services.private_storage import StorageError, remove_private_file

logger = logging.getLogger("harbour.public_reports")

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
CATEGORIES = (
    "GENERAL",
    "PLUMBING",
    "ELECTRICAL",
    "CARPENTRY",
    "HVAC",
    "APPLIANCE",
    "CLEANING",
    "SAFETY",
    "SECURITY",
    "OTHER",
)
PUBLIC_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE = re.compile(r"\+?[0-9 ()\-]{7,20}")


class PublicReportNotFound(Exception):
    pass


class PublicReportInvalid(Exception):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def _reference(database: Session, opaque_token: str) -> QRReference:
    if not TOKEN_PATTERN.fullmatch(opaque_token or ""):
        raise PublicReportNotFound
    token_hash = hashlib.sha256(opaque_token.encode("ascii")).hexdigest()
    reference = database.scalar(
        select(QRReference).where(
            QRReference.token_hash == token_hash,
            QRReference.is_active.is_(True),
            QRReference.target_type.in_((QRTargetType.ROOM, QRTargetType.ASSET)),
        )
    )
    if reference is None:
        raise PublicReportNotFound
    return reference


def _target(
    database: Session, reference: QRReference
) -> tuple[Organization, Room | None, Asset | None]:
    organization = database.scalar(
        select(Organization).where(
            Organization.id == reference.organization_id,
            Organization.is_active.is_(True),
        )
    )
    if organization is None:
        raise PublicReportNotFound
    if reference.target_type == QRTargetType.ROOM:
        room = database.scalar(
            select(Room).where(
                Room.organization_id == organization.id,
                Room.id == reference.target_id,
                Room.is_active.is_(True),
            )
        )
        if room is None:
            raise PublicReportNotFound
        return organization, room, None
    asset = database.scalar(
        select(Asset).where(
            Asset.organization_id == organization.id,
            Asset.id == reference.target_id,
            Asset.asset_status != AssetStatus.RETIRED,
        )
    )
    if asset is None:
        raise PublicReportNotFound
    room = (
        database.scalar(
            select(Room).where(
                Room.organization_id == organization.id, Room.id == asset.room_id
            )
        )
        if asset.room_id is not None
        else None
    )
    return organization, room, asset


def describe(database: Session, opaque_token: str) -> dict[str, object]:
    """Minimal, non-sensitive details shown on the public report form."""
    reference = _reference(database, opaque_token)
    organization, room, asset = _target(database, reference)
    return {
        "organization_name": organization.name,
        "location_label": asset.name if asset is not None else room.name,
        "location_detail": (
            f"{asset.asset_type.replace('_', ' ').title()}"
            + (f" · {room.name}" if room is not None else "")
            if asset is not None
            else room.room_type.value.replace("_", " ").title()
        ),
        "categories": list(CATEGORIES),
    }


def _clean(value: str | None, field: str, *, minimum: int, maximum: int, label: str) -> str:
    text = " ".join((value or "").split()) if field != "description" else (value or "").strip()
    if len(text) < minimum:
        raise PublicReportInvalid(field, f"{label} is required.")
    if len(text) > maximum:
        raise PublicReportInvalid(field, f"{label} must be {maximum} characters or fewer.")
    return text


def submit(
    database: Session,
    opaque_token: str,
    *,
    reporter_name: str | None,
    reporter_contact: str | None,
    title: str | None,
    description: str | None,
    category: str | None,
    photo: BinaryIO | None = None,
    photo_filename: str | None = None,
) -> dict[str, object]:
    reference = _reference(database, opaque_token)
    organization, room, asset = _target(database, reference)

    name = _clean(reporter_name, "reporter_name", minimum=2, maximum=120, label="Your name")
    contact = _clean(
        reporter_contact, "reporter_contact", minimum=5, maximum=320, label="Phone or email"
    )
    if not (_EMAIL.fullmatch(contact) or _PHONE.fullmatch(contact)):
        raise PublicReportInvalid(
            "reporter_contact", "Enter a valid phone number or email address."
        )
    summary = _clean(title, "title", minimum=3, maximum=180, label="What's the problem")
    details = _clean(description, "description", minimum=1, maximum=5000, label="Details")
    chosen_category = (category or "GENERAL").strip().upper()
    if chosen_category not in CATEGORIES:
        raise PublicReportInvalid("category", "Choose a category from the list.")

    request = MaintenanceRequest(
        organization_id=organization.id,
        created_by=None,
        source=RequestSource.PUBLIC_QR,
        reporter_name=name,
        reporter_contact=contact,
        room_id=room.id if room is not None else None,
        asset_id=asset.id if asset is not None else None,
        title=summary,
        description=details,
        category=chosen_category,
        priority=Priority.MEDIUM,
        status=RequestStatus.OPEN,
        public_tracking_code=new_ticket_code(database),
    )
    stored_key: str | None = None
    try:
        database.add(request)
        database.flush()
        database.add(
            MaintenanceRequestStatusHistory(
                organization_id=organization.id,
                maintenance_request_id=request.id,
                previous_status=None,
                new_status=RequestStatus.OPEN,
                actor_user_id=None,
                note="Reported by scanning a QR code",
            )
        )
        if photo is not None and photo_filename:
            filename = _safe_filename(photo_filename)
            stored_key = f"attachments/{organization.id}/{uuid.uuid4().hex}.bin"
            size, mime_type, checksum = _store_upload(photo, stored_key, filename)
            if mime_type not in PUBLIC_PHOTO_TYPES:
                raise AttachmentInvalid("Only JPEG, PNG or WebP photos are accepted")
            database.add(
                FileMetadata(
                    organization_id=organization.id,
                    uploaded_by_user_id=None,
                    storage_key=stored_key,
                    original_filename=filename,
                    mime_type=mime_type,
                    size_bytes=size,
                    resource_type="MAINTENANCE_REQUEST",
                    resource_id=request.id,
                    checksum_sha256=checksum,
                )
            )
        from app.core.scopes import managers_covering
        from app.services.teams import route_request

        # v2 stage 4: route the report to a team (and maybe a technician).
        database.flush()
        route_request(database, request, None)
        # v2 stage 3: tell the managers who run this place (fallback: all).
        recipients = managers_covering(database, organization.id, room)
        location = asset.name if asset is not None else room.name
        for recipient_id in recipients:
            _add_notification(
                database,
                organization_id=organization.id,
                recipient_user_id=recipient_id,
                notification_type="MAINTENANCE_REPORTED",
                title=f"New QR report: {location}",
                message=summary,
                event_key=f"maintenance-public:{request.id}:{recipient_id}",
                resource_type="MAINTENANCE_REQUEST",
                resource_id=request.id,
            )
        database.commit()
    except Exception:
        database.rollback()
        if stored_key is not None:
            try:
                remove_private_file(stored_key)
            except (StorageError, OSError):
                logger.warning("Failed to clean up a public report photo after an error")
        raise
    return {
        "reference": f"HR-{request.id:05d}",
        "ticket": display_ticket(request.public_tracking_code),
        "organization_name": organization.name,
        "location_label": location,
    }


# ---------------------------------------------------------------- tracking
_TICKET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_TICKET_LENGTH = 10
_STATUS_WORDS = {
    RequestStatus.OPEN: "Received — waiting for the team",
    RequestStatus.ASSIGNED: "Someone has been given this job",
    RequestStatus.IN_PROGRESS: "Being worked on",
    RequestStatus.ON_HOLD: "On hold",
    RequestStatus.COMPLETED: "Fixed",
    RequestStatus.CANCELLED: "Closed",
}


def new_ticket_code(database: Session) -> str:
    import secrets

    from sqlalchemy import select as _select

    for _ in range(10):
        code = "".join(secrets.choice(_TICKET_ALPHABET) for _ in range(_TICKET_LENGTH))
        if database.scalar(_select(MaintenanceRequest.id).where(MaintenanceRequest.public_tracking_code == code)) is None:
            return code
    raise RuntimeError("Could not create a ticket number")


def display_ticket(code: str | None) -> str | None:
    return f"{code[:5]}-{code[5:]}" if code else None


def track(database: Session, raw: str) -> dict[str, object] | None:
    """What a QR reporter may see about their own report: no names, no notes."""
    from sqlalchemy import select as _select

    code = "".join(ch for ch in (raw or "").upper() if ch.isalnum())
    if len(code) != _TICKET_LENGTH:
        return None
    request = database.scalar(_select(MaintenanceRequest).where(MaintenanceRequest.public_tracking_code == code))
    if request is None:
        return None
    organization = database.get(Organization, request.organization_id)
    room = database.get(Room, request.room_id) if request.room_id else None
    return {
        "ticket": display_ticket(code),
        "title": request.title,
        "status": request.status.value,
        "status_text": _STATUS_WORDS.get(request.status, request.status.value.title()),
        "organization_name": organization.name if organization else None,
        "location_label": room.name if room else None,
        "reported_at": request.created_at,
        "updated_at": request.updated_at,
        "completed_at": request.completed_at,
    }
