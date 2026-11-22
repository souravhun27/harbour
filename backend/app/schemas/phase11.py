from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.organization import StrictRequest


class MaintenanceAttachmentView(StrictRequest):
    id: int
    original_filename: str
    mime_type: str
    size_bytes: int
    uploaded_by_name: str
    created_at: datetime
    content_url: str


class MaintenanceAttachmentList(StrictRequest):
    items: list[MaintenanceAttachmentView]
    total: int
    limit: int
    offset: int
    max_per_request: int = Field(ge=1)
    max_file_bytes: int = Field(ge=1)


class QRResourceView(StrictRequest):
    target_type: Literal["ROOM", "ASSET"]
    target_id: int
    label: str
    detail: str
    is_active: bool


class QRResourceList(StrictRequest):
    items: list[QRResourceView]
    total: int
    limit: int
    offset: int


class QRCodeCreate(StrictRequest):
    target_type: Literal["ROOM", "ASSET"]
    target_id: int = Field(gt=0)


class QRCodeView(StrictRequest):
    id: int
    target_type: Literal["ROOM", "ASSET"]
    target_id: int
    target_label: str
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None
    image_available: bool
    # Only in the create response: the link inside the printed code, shown once
    # so the form can be opened on this computer (it is never stored readable).
    public_url: str | None = None


class QRCodeList(StrictRequest):
    items: list[QRCodeView]
    total: int
    limit: int
    offset: int


class QRResolutionView(StrictRequest):
    organization_id: int
    organization_name: str
    target_type: Literal["ROOM", "ASSET"]
    target_id: int
    label: str
    detail: str
