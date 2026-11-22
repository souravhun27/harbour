"""Public endpoints behind printed room/asset QR codes (no account required)."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.rate_limit import rate_limiter
from app.db.session import get_db
from app.services import public_reports
from app.services.maintenance_attachments import (
    AttachmentInvalid,
    AttachmentStorageFailure,
    AttachmentTooLarge,
)

router = APIRouter(prefix="/api/v1/public/qr", tags=["public QR reports"])

_NOT_FOUND = "This QR code is not active. Please contact the property team."


@router.get(
    "/{opaque_token}",
    dependencies=[Depends(rate_limiter(max_requests=60, window_seconds=300, scope="public_qr_view", always=True))],
)
def describe_public_report_target(
    opaque_token: str, database: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        return public_reports.describe(database, opaque_token)
    except public_reports.PublicReportNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None


@router.post(
    "/{opaque_token}/reports",
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(rate_limiter(max_requests=5, window_seconds=900, scope="public_qr_report", always=True))
    ],
)
def submit_public_report(
    opaque_token: str,
    reporter_name: str = Form(default="", max_length=200),
    reporter_contact: str = Form(default="", max_length=400),
    title: str = Form(default="", max_length=300),
    description: str = Form(default="", max_length=6000),
    category: str = Form(default="GENERAL", max_length=40),
    website: str = Form(default="", max_length=200),
    photo: UploadFile | None = File(default=None),
    database: Session = Depends(get_db),
) -> dict[str, object]:
    # Honeypot: real people never see or fill this field; bots usually do.
    if website.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The report could not be accepted.")
    try:
        return public_reports.submit(
            database,
            opaque_token,
            reporter_name=reporter_name,
            reporter_contact=reporter_contact,
            title=title,
            description=description,
            category=category,
            photo=photo.file if photo is not None and photo.filename else None,
            photo_filename=photo.filename if photo is not None else None,
        )
    except public_reports.PublicReportNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except public_reports.PublicReportInvalid as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            [{"loc": ["body", exc.field], "msg": exc.message, "type": "value_error"}],
        ) from None
    except AttachmentTooLarge:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The photo is too large.") from None
    except AttachmentInvalid as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc) or "Unsupported photo.") from None
    except AttachmentStorageFailure:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The photo couldn't be saved. Try again without it.") from None
