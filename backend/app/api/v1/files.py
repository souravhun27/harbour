from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.phase11 import MaintenanceAttachmentList, MaintenanceAttachmentView
from app.services import maintenance_attachments as attachment_service


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, attachment_service.AttachmentNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Maintenance request or attachment not found",
        ) from None
    if isinstance(error, attachment_service.AttachmentForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Attachments are not available for this request state",
        ) from None
    if isinstance(error, attachment_service.AttachmentConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error) or "The attachment conflicts with the current request",
        ) from None
    if isinstance(error, attachment_service.AttachmentTooLarge):
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The file exceeds the configured upload size limit",
        ) from None
    if isinstance(error, attachment_service.AttachmentInvalid):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(error) or "The file type is not supported",
        ) from None
    if isinstance(error, attachment_service.AttachmentStorageFailure):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The attachment could not be stored safely",
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (
        attachment_service.AttachmentNotFound,
        attachment_service.AttachmentForbidden,
        attachment_service.AttachmentConflict,
        attachment_service.AttachmentTooLarge,
        attachment_service.AttachmentInvalid,
        attachment_service.AttachmentStorageFailure,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


@router.get(
    "/{organization_id}/maintenance-requests/{request_id}/attachments",
    response_model=MaintenanceAttachmentList,
)
def get_request_attachments(
    organization_id: int,
    request_id: int,
    limit: int = Query(default=50, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceAttachmentList:
    rows, total = _call(
        attachment_service.list_attachments,
        database,
        organization_id,
        request_id,
        current_user,
        limit=limit,
        offset=offset,
    )
    return MaintenanceAttachmentList(
        items=[
            MaintenanceAttachmentView.model_validate(
                attachment_service.attachment_view(row)
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
        max_per_request=settings.max_attachments_per_request,
        max_file_bytes=settings.max_upload_file_bytes,
    )


@router.post(
    "/{organization_id}/maintenance-requests/{request_id}/attachments",
    response_model=MaintenanceAttachmentView,
    status_code=status.HTTP_201_CREATED,
)
def post_request_attachment(
    organization_id: int,
    request_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> MaintenanceAttachmentView:
    metadata = _call(
        attachment_service.upload_attachment,
        database,
        organization_id,
        request_id,
        current_user,
        filename=file.filename,
        source=file.file,
    )
    return MaintenanceAttachmentView.model_validate(
        attachment_service.attachment_view(metadata)
    )


@router.get(
    "/{organization_id}/files/{file_id}/content",
    response_class=FileResponse,
)
def get_file_content(
    organization_id: int,
    file_id: int,
    inline: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> FileResponse:
    metadata, path = _call(
        attachment_service.get_attachment,
        database,
        organization_id,
        file_id,
        current_user,
    )
    disposition = (
        "inline"
        if inline and metadata.mime_type.startswith("image/")
        else "attachment"
    )
    return FileResponse(
        path=path,
        media_type=metadata.mime_type,
        filename=metadata.original_filename,
        content_disposition_type=disposition,
        headers={
            "Cache-Control": "private, no-store",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )
