from datetime import datetime

from pydantic import Field, field_validator

from app.db.enums import AssignmentStatus, Priority, RequestSource, RequestStatus
from app.schemas.organization import StrictRequest


# ── Sub-issue schemas ─────────────────────────────────────────────────────────

class MaintenanceIssueCreate(StrictRequest):
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(min_length=1, max_length=5000)
    category: str = Field(default="GENERAL", min_length=1, max_length=80)
    priority: Priority = Priority.MEDIUM

    @field_validator("title", "description", "category")
    @classmethod
    def trim_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank")
        return value


class MaintenanceIssueResolveRequest(StrictRequest):
    resolution_notes: str | None = Field(default=None, max_length=2000)


class MaintenanceIssueView(StrictRequest):
    id: int
    maintenance_request_id: int
    title: str
    description: str
    category: str
    priority: Priority
    status: RequestStatus
    resolved_at: datetime | None
    resolved_by_user_id: int | None
    resolved_by_name: str | None = None
    resolution_notes: str | None
    created_at: datetime
    updated_at: datetime


# ── Main request schemas ──────────────────────────────────────────────────────

class MaintenanceRequestCreate(StrictRequest):
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(min_length=1, max_length=5000)
    category: str = Field(min_length=1, max_length=80)
    priority: Priority = Priority.MEDIUM
    room_id: int | None = Field(default=None, gt=0)
    asset_id: int | None = Field(default=None, gt=0)
    # WP2: optional child issues for reporting multiple problems
    issues: list[MaintenanceIssueCreate] = Field(default_factory=list)

    @field_validator("title", "description", "category")
    @classmethod
    def trim_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank")
        return value


class MaintenanceRequestPatch(StrictRequest):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    description: str | None = Field(default=None, min_length=1, max_length=5000)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    priority: Priority | None = None
    room_id: int | None = Field(default=None, gt=0)
    asset_id: int | None = Field(default=None, gt=0)

    @field_validator("title", "description", "category")
    @classmethod
    def trim_nonblank(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank")
        return value

    @field_validator("title", "description", "category", "priority")
    @classmethod
    def reject_null_fields(cls, value):
        if value is None:
            raise ValueError("Fields cannot be null")
        return value


class AssignmentCreate(StrictRequest):
    staff_membership_id: int = Field(gt=0)


class WorkNoteCreate(StrictRequest):
    note: str = Field(min_length=1, max_length=4000)

    @field_validator("note")
    @classmethod
    def trim_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Note must not be blank")
        return value


class TransitionRequest(StrictRequest):
    note: str | None = Field(default=None, min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def trim_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Note must not be blank")
        return value


class HoldRequest(StrictRequest):
    note: str = Field(min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def trim_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A hold reason must not be blank")
        return value


class MaintenanceAssignmentView(StrictRequest):
    id: int
    staff_membership_id: int | None
    staff_name: str
    assigned_at: datetime
    accepted_at: datetime | None


class MaintenanceAssignmentHistoryView(MaintenanceAssignmentView):
    assigned_by_user_id: int | None
    assigned_by_name: str | None
    ended_at: datetime | None
    status: AssignmentStatus


class MaintenanceRequestSummaryView(StrictRequest):
    id: int
    organization_id: int
    created_by: int | None
    source: RequestSource = RequestSource.MEMBER
    reporter_name: str | None = None
    reporter_contact: str | None = None
    room_id: int | None
    asset_id: int | None
    title: str
    description: str
    category: str
    priority: Priority
    status: RequestStatus
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    team_id: int | None = None  # v2 stage 4
    team_name: str | None = None
    room_name: str | None = None  # v2: show "A-101", not "Room #8"
    asset_name: str | None = None
    current_assignment: MaintenanceAssignmentView | None
    issue_count: int = 0
    resolved_issue_count: int = 0


class WorkNoteView(StrictRequest):
    id: int
    author_user_id: int | None
    author_name: str
    note: str
    created_at: datetime


class StatusHistoryView(StrictRequest):
    id: int
    previous_status: RequestStatus | None
    new_status: RequestStatus
    actor_user_id: int | None
    actor_name: str
    note: str | None
    created_at: datetime


class MaintenanceRequestView(MaintenanceRequestSummaryView):
    assignment_history: list[MaintenanceAssignmentHistoryView]
    work_notes: list[WorkNoteView]
    status_history: list[StatusHistoryView]
    issues: list[MaintenanceIssueView] = Field(default_factory=list)


class MaintenanceRequestList(StrictRequest):
    items: list[MaintenanceRequestSummaryView]
    total: int
    limit: int
    offset: int


# ── Room On-Call Views (WP2) ──────────────────────────────────────────────────

class RoomHierarchyInfo(StrictRequest):
    building_id: int | None = None
    building_name: str | None = None
    block_id: int | None = None
    block_name: str | None = None
    floor_id: int | None = None
    floor_number: int | None = None
    floor_label: str | None = None
    path: str


class RoomOnCallView(StrictRequest):
    room_id: int
    organization_id: int
    name: str
    room_type: str
    description: str | None
    capacity: int | None
    is_active: bool
    is_bookable: bool
    amenities: list[str]
    hierarchy: RoomHierarchyInfo
    open_complaints: list[MaintenanceRequestView]
    complaint_history: list[MaintenanceRequestView]
    assigned_staff_names: list[str]
