from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.schemas.experience import (
    ConversationCreate,
    ExperienceSettingsPatch,
    FieldCreate,
    FieldPatch,
    FieldValueRequest,
    LayoutRequest,
    MessageCreate,
    PersonalLayoutRequest,
    PresetChangeRequest,
    RoleName,
)
from app.services import conversations as conversation_service
from app.services import experience as experience_service
from app.services.platform_admin import setting_value as platform_setting
from app.services import information_fields as field_service
from app.services.experience import (
    ExperienceForbidden,
    ExperienceInvalid,
    ExperienceNotFound,
)

router = APIRouter()


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except ExperienceNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None
    except ExperienceForbidden as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "Insufficient permissions") from None
    except ExperienceInvalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None


def _dump(items) -> list[dict]:
    return [item.model_dump() for item in items]


def _conversations_enabled(database: Session) -> None:
    if not platform_setting(database, "conversations_enabled"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Conversations are disabled by the platform"
        )


# ------------------------------------------------------------ dashboards
@router.get("/{organization_id}/dashboard")
def get_dashboard(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(experience_service.effective_dashboard, database, organization_id, user)


@router.put("/{organization_id}/dashboard/preferences")
def save_personal_dashboard(
    organization_id: int,
    request: PersonalLayoutRequest,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        experience_service.save_personal,
        database,
        organization_id,
        user,
        _dump(request.sections),
    )


@router.delete("/{organization_id}/dashboard/preferences")
def reset_personal_dashboard(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(experience_service.reset_personal, database, organization_id, user)


@router.get("/{organization_id}/experience")
def get_experience(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(experience_service.get_experience, database, organization_id, user)


@router.put("/{organization_id}/experience/layouts/{role}")
def save_layout(
    organization_id: int,
    role: RoleName,
    request: LayoutRequest,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        experience_service.save_draft,
        database,
        organization_id,
        user,
        role,
        _dump(request.sections),
    )


@router.post("/{organization_id}/experience/layouts/{role}/publish")
def publish_layout(
    organization_id: int,
    role: RoleName,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(experience_service.publish_layout, database, organization_id, user, role)


@router.post("/{organization_id}/experience/layouts/{role}/reset")
def reset_layout(
    organization_id: int,
    role: RoleName,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(experience_service.reset_layout, database, organization_id, user, role)


@router.patch("/{organization_id}/experience/settings")
def update_settings(
    organization_id: int,
    request: ExperienceSettingsPatch,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        experience_service.update_settings,
        database,
        organization_id,
        user,
        labels=request.labels,
        disabled_features=request.disabled_features,
    )


@router.post("/{organization_id}/experience/preset")
def change_preset(
    organization_id: int,
    request: PresetChangeRequest,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        experience_service.change_preset,
        database,
        organization_id,
        user,
        preset=request.preset,
        strategy=request.strategy,
        confirm=request.confirm,
    )


# ------------------------------------------------------------ custom fields
@router.get("/{organization_id}/information/fields")
def list_member_fields(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(field_service.list_for_member, database, organization_id, user)


@router.get("/{organization_id}/information/fields/manage")
def list_manager_fields(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(field_service.list_for_manager, database, organization_id, user)


@router.post("/{organization_id}/information/fields", status_code=status.HTTP_201_CREATED)
def create_field(
    organization_id: int,
    request: FieldCreate,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        field_service.create_field, database, organization_id, user, request.model_dump()
    )


@router.patch("/{organization_id}/information/fields/{field_id}")
def update_field(
    organization_id: int,
    field_id: int,
    request: FieldPatch,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        field_service.update_field,
        database,
        organization_id,
        user,
        field_id,
        request.model_dump(exclude_unset=True),
    )


@router.put("/{organization_id}/information/fields/{field_id}/value")
def set_field_value(
    organization_id: int,
    field_id: int,
    request: FieldValueRequest,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        field_service.set_value, database, organization_id, user, field_id, request.value
    )


# ------------------------------------------------------------ conversations
@router.post("/{organization_id}/conversations", status_code=status.HTTP_201_CREATED)
def start_conversation(
    organization_id: int,
    request: ConversationCreate,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    _conversations_enabled(database)
    return _call(
        conversation_service.start_conversation,
        database,
        organization_id,
        user,
        request.subject,
        request.body,
    )


@router.get("/{organization_id}/conversations")
def list_conversations(
    organization_id: int,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(OPEN|RESOLVED)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        conversation_service.list_conversations,
        database,
        organization_id,
        user,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/{organization_id}/conversations/unread-count")
def conversation_unread_count(
    organization_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return {
        "unread_count": _call(
            conversation_service.unread_count, database, organization_id, user
        )
    }


@router.get("/{organization_id}/conversations/{conversation_id}")
def get_conversation(
    organization_id: int,
    conversation_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        conversation_service.get_conversation, database, organization_id, conversation_id, user
    )


@router.post("/{organization_id}/conversations/{conversation_id}/messages")
def send_message(
    organization_id: int,
    conversation_id: int,
    request: MessageCreate,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    _conversations_enabled(database)
    return _call(
        conversation_service.send_message,
        database,
        organization_id,
        conversation_id,
        user,
        request.body,
    )


@router.post("/{organization_id}/conversations/{conversation_id}/resolve")
def resolve_conversation(
    organization_id: int,
    conversation_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        conversation_service.set_status, database, organization_id, conversation_id, user, True
    )


@router.post("/{organization_id}/conversations/{conversation_id}/reopen")
def reopen_conversation(
    organization_id: int,
    conversation_id: int,
    user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
):
    return _call(
        conversation_service.set_status, database, organization_id, conversation_id, user, False
    )
