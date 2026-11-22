from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.models import (
    OrganizationContact,
    OrganizationDashboardPreference,
    OrganizationInformationSection,
    OrganizationProfile,
    User,
)
from app.db.session import get_db
from app.schemas.organization_information import (
    DashboardPreferencePatch,
    DashboardPreferenceView,
    OrganizationContactCreate,
    OrganizationContactPatch,
    OrganizationContactView,
    OrganizationInformationManage,
    OrganizationInformationPublic,
    OrganizationInformationSectionCreate,
    OrganizationInformationSectionPatch,
    OrganizationInformationSectionView,
    OrganizationProfilePatch,
    OrganizationProfileView,
)
from app.services import organization_information as information_service


router = APIRouter()


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, information_service.InformationNotFound):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization information not found",
        ) from None
    if isinstance(error, information_service.InformationForbidden):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        ) from None
    if isinstance(error, information_service.InformationConflict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error) or "The organization information conflicts with current data",
        ) from None
    raise error


def _call(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except (
        information_service.InformationNotFound,
        information_service.InformationForbidden,
        information_service.InformationConflict,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")


def _contact_view(contact: OrganizationContact) -> dict[str, object]:
    return {
        "id": contact.id,
        "display_name": contact.display_name,
        "category": contact.category,
        "phone": contact.phone,
        "email": contact.email,
        "availability": contact.availability,
        "description": contact.description,
        "location": contact.location,
        "audience": contact.audience,
        "is_emergency": contact.is_emergency,
        "display_order": contact.display_order,
        "is_published": contact.is_published,
        "is_archived": contact.is_archived,
        "updated_at": contact.updated_at,
    }


def _section_view(section: OrganizationInformationSection) -> dict[str, object]:
    return {
        "id": section.id,
        "section_type": section.section_type,
        "title": section.title,
        "content": section.content,
        "audience": section.audience,
        "display_order": section.display_order,
        "is_published": section.is_published,
        "is_archived": section.is_archived,
        "updated_at": section.updated_at,
    }


def _information_view(data: dict[str, object], *, manager: bool):
    data = {
        **data,
        "contacts": [_contact_view(item) for item in data["contacts"]],
        "sections": [_section_view(item) for item in data["sections"]],
    }
    response_type = OrganizationInformationManage if manager else OrganizationInformationPublic
    return response_type.model_validate(data)


def _profile_view(profile: OrganizationProfile) -> OrganizationProfileView:
    return OrganizationProfileView.model_validate(
        {
            field: getattr(profile, field)
            for field in information_service.PROFILE_FIELDS
        }
        | {"updated_at": profile.updated_at}
    )


@router.get(
    "/{organization_id}/information",
    response_model=OrganizationInformationPublic,
)
def get_published_information(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationPublic:
    data = _call(
        information_service.published_information,
        database,
        organization_id,
        current_user,
    )
    return _information_view(data, manager=False)


@router.get(
    "/{organization_id}/information/manage",
    response_model=OrganizationInformationManage,
)
def get_managed_information(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationManage:
    data = _call(
        information_service.management_information,
        database,
        organization_id,
        current_user,
    )
    return _information_view(data, manager=True)


@router.patch(
    "/{organization_id}/information/profile",
    response_model=OrganizationProfileView,
)
def patch_information_profile(
    organization_id: int,
    payload: OrganizationProfilePatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationProfileView:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    profile = _call(
        information_service.update_profile,
        database,
        organization_id,
        current_user,
        payload,
    )
    return _profile_view(profile)


@router.post(
    "/{organization_id}/information/contacts",
    response_model=OrganizationContactView,
    status_code=status.HTTP_201_CREATED,
)
def post_information_contact(
    organization_id: int,
    payload: OrganizationContactCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationContactView:
    contact = _call(
        information_service.create_contact,
        database,
        organization_id,
        current_user,
        payload,
    )
    return OrganizationContactView.model_validate(_contact_view(contact))


@router.patch(
    "/{organization_id}/information/contacts/{contact_id}",
    response_model=OrganizationContactView,
)
def patch_information_contact(
    organization_id: int,
    contact_id: int,
    payload: OrganizationContactPatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationContactView:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    contact = _call(
        information_service.update_contact,
        database,
        organization_id,
        contact_id,
        current_user,
        payload,
    )
    return OrganizationContactView.model_validate(_contact_view(contact))


@router.delete(
    "/{organization_id}/information/contacts/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_information_contact(
    organization_id: int,
    contact_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> None:
    _call(
        information_service.delete_contact,
        database,
        organization_id,
        contact_id,
        current_user,
    )


@router.post(
    "/{organization_id}/information/publish",
    response_model=OrganizationInformationManage,
)
def publish_all_information(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationManage:
    data = _call(
        information_service.publish_information,
        database,
        organization_id,
        current_user,
        publish=True,
    )
    return _information_view(data, manager=True)


@router.post(
    "/{organization_id}/information/unpublish",
    response_model=OrganizationInformationManage,
)
def unpublish_all_information(
    organization_id: int,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationManage:
    data = _call(
        information_service.publish_information,
        database,
        organization_id,
        current_user,
        publish=False,
    )
    return _information_view(data, manager=True)


@router.post(
    "/{organization_id}/information/sections",
    response_model=OrganizationInformationSectionView,
    status_code=status.HTTP_201_CREATED,
)
def post_information_section(
    organization_id: int,
    payload: OrganizationInformationSectionCreate,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationSectionView:
    section = _call(
        information_service.create_section,
        database,
        organization_id,
        current_user,
        payload,
    )
    return OrganizationInformationSectionView.model_validate(_section_view(section))


@router.patch(
    "/{organization_id}/information/sections/{section_id}",
    response_model=OrganizationInformationSectionView,
)
def patch_information_section(
    organization_id: int,
    section_id: int,
    payload: OrganizationInformationSectionPatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> OrganizationInformationSectionView:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one field must be provided",
        )
    section = _call(
        information_service.update_section,
        database,
        organization_id,
        section_id,
        current_user,
        payload,
    )
    return OrganizationInformationSectionView.model_validate(_section_view(section))


@router.patch(
    "/{organization_id}/information/preferences",
    response_model=DashboardPreferenceView,
)
def patch_dashboard_preferences(
    organization_id: int,
    payload: DashboardPreferencePatch,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> DashboardPreferenceView:
    preferences = _call(
        information_service.update_dashboard_preferences,
        database,
        organization_id,
        current_user,
        payload,
    )
    return DashboardPreferenceView.model_validate(
        {
            "manager_widgets": preferences.manager_widgets,
            "resident_sections": preferences.resident_sections,
        }
    )
