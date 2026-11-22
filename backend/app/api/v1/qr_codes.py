import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.enums import QRTargetType
from app.db.models import User
from app.db.session import get_db
from app.schemas.phase11 import (
    QRCodeCreate,
    QRCodeList,
    QRCodeView,
    QRResolutionView,
    QRResourceList,
    QRResourceView,
)
from app.services import qr_codes as qr_service


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, qr_service.QRNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="QR code or resource not found",
        ) from None
    if isinstance(error, qr_service.QRForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, qr_service.QRConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active QR code already exists or the operation conflicts with current state",
        ) from None
    if isinstance(error, qr_service.QRStorageFailure):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The QR code could not be stored safely",
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (
        qr_service.QRNotFound,
        qr_service.QRForbidden,
        qr_service.QRConflict,
        qr_service.QRStorageFailure,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


@router.get(
    "/organizations/{organization_id}/qr/resources",
    response_model=QRResourceList,
)
def get_qr_resources(
    organization_id: int,
    target_type: QRTargetType | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> QRResourceList:
    if target_type == QRTargetType.MAINTENANCE_REQUEST:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="QR codes are supported for rooms and assets only",
        )
    items, total = _call(
        qr_service.list_resources,
        database,
        organization_id,
        current_user,
        target_type=target_type,
        limit=limit,
        offset=offset,
    )
    return QRResourceList(
        items=[QRResourceView.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/organizations/{organization_id}/qr-codes",
    response_model=QRCodeList,
)
def get_qr_codes(
    organization_id: int,
    target_type: QRTargetType | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> QRCodeList:
    if target_type == QRTargetType.MAINTENANCE_REQUEST:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="QR codes are supported for rooms and assets only",
        )
    items, total = _call(
        qr_service.list_qr_codes,
        database,
        organization_id,
        current_user,
        target_type=target_type,
        limit=limit,
        offset=offset,
    )
    return QRCodeList(
        items=[QRCodeView.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organizations/{organization_id}/qr-codes",
    response_model=QRCodeView,
    status_code=status.HTTP_201_CREATED,
)
def post_qr_code(
    organization_id: int,
    payload: QRCodeCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> QRCodeView:
    reference = _call(
        qr_service.create_qr_code,
        database,
        organization_id,
        current_user,
        QRTargetType(payload.target_type),
        payload.target_id,
    )
    item = qr_service._view(database, reference)
    item["public_url"] = getattr(reference, "public_url", None)
    return QRCodeView.model_validate(item)


@router.get(
    "/organizations/{organization_id}/qr-codes/{qr_id}/image",
    response_class=FileResponse,
)
def get_qr_image(
    organization_id: int,
    qr_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> FileResponse:
    path = _call(
        qr_service.get_qr_image,
        database,
        organization_id,
        qr_id,
        current_user,
    )
    return FileResponse(
        path=path,
        media_type="image/png",
        filename=f"harbour-qr-{qr_id}.png",
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, no-store",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )


@router.post(
    "/organizations/{organization_id}/qr-codes/{qr_id}/revoke",
    response_model=QRCodeView,
)
def post_qr_revoke(
    organization_id: int,
    qr_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> QRCodeView:
    reference = _call(
        qr_service.revoke_qr_code,
        database,
        organization_id,
        qr_id,
        current_user,
    )
    return QRCodeView.model_validate(qr_service._view(database, reference))


@router.get(
    "/qr-codes/resolve/{opaque_token}",
    response_model=QRResolutionView,
)
def get_qr_resolution(
    opaque_token: str,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> QRResolutionView:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", opaque_token):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="QR code or resource not found",
        )
    result = _call(qr_service.resolve_qr_code, database, opaque_token, current_user)
    return QRResolutionView.model_validate(result)

