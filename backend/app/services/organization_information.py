from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pydantic import ValidationError

from app.db.enums import MANAGEMENT_ROLES, MembershipRole, MembershipStatus
from app.db.models import (
    Organization,
    OrganizationContact,
    OrganizationDashboardPreference,
    OrganizationInformationSection,
    OrganizationMembership,
    OrganizationProfile,
    User,
)
from app.schemas.organization_information import (
    DashboardPreferencePatch,
    OrganizationContactCreate,
    OrganizationContactPatch,
    OrganizationInformationSectionCreate,
    OrganizationInformationSectionPatch,
    OrganizationProfilePatch,
)
from app.schemas.organization import OrganizationSettings


class InformationNotFound(Exception):
    pass


class InformationForbidden(Exception):
    pass


class InformationConflict(Exception):
    pass


PROFILE_FIELDS = tuple(OrganizationProfilePatch.model_fields)


def _member(
    database: Session,
    organization_id: int,
    user: User,
    *,
    manager: bool = False,
) -> tuple[OrganizationMembership, Organization]:
    organization = database.scalar(
        select(Organization).where(
            Organization.id == organization_id,
            Organization.is_active.is_(True),
        )
    )
    if organization is None:
        raise InformationNotFound
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            OrganizationMembership.role.in_(MANAGEMENT_ROLES)
            if manager
            else OrganizationMembership.role.in_(tuple(MembershipRole)),
        )
    )
    if membership is None:
        raise InformationForbidden
    try:
        OrganizationSettings.model_validate(organization.settings)
    except ValidationError as exc:
        raise InformationConflict("Organization timezone settings are invalid") from exc
    return membership, organization


def _profile_data(profile: OrganizationProfile | None) -> dict[str, object]:
    if profile is None:
        return {
            **{field: None for field in PROFILE_FIELDS},
            "is_published": False,
            "updated_at": None,
        }
    return {field: getattr(profile, field) for field in PROFILE_FIELDS} | {
        "updated_at": profile.updated_at
    }


def _ensure_preferences(
    database: Session, organization_id: int
) -> OrganizationDashboardPreference:
    preferences = database.get(OrganizationDashboardPreference, organization_id)
    if preferences is None:
        preferences = OrganizationDashboardPreference(organization_id=organization_id)
        database.add(preferences)
        try:
            database.flush()
        except IntegrityError as exc:
            database.rollback()
            raise InformationConflict(
                "Dashboard preferences were updated concurrently; retry the request."
            ) from exc
    return preferences


def _save(database: Session) -> None:
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise InformationConflict(
            "The organization information could not be saved."
        ) from exc


def audiences_for_role(role: MembershipRole) -> tuple[str, ...]:
    return ("ALL", {
        MembershipRole.RESIDENT: "RESIDENTS",
        MembershipRole.STAFF: "STAFF",
        MembershipRole.MANAGER: "MANAGERS",
        MembershipRole.ORGANIZATION_ADMIN: "MANAGERS",
        MembershipRole.OWNER: "MANAGERS",
    }[role])


def published_information(
    database: Session, organization_id: int, user: User
) -> dict[str, object]:
    membership, organization = _member(database, organization_id, user)
    audiences = audiences_for_role(membership.role)
    profile = database.scalar(
        select(OrganizationProfile).where(
            OrganizationProfile.organization_id == organization_id,
            OrganizationProfile.is_published.is_(True),
        )
    )
    contacts = list(
        database.scalars(
            select(OrganizationContact)
            .where(
                OrganizationContact.organization_id == organization_id,
                OrganizationContact.is_published.is_(True),
                OrganizationContact.is_archived.is_(False),
                OrganizationContact.audience.in_(audiences),
            )
            .order_by(
                OrganizationContact.display_order.asc(), OrganizationContact.id.asc()
            )
        )
    )
    sections = list(
        database.scalars(
            select(OrganizationInformationSection)
            .where(
                OrganizationInformationSection.organization_id == organization_id,
                OrganizationInformationSection.is_published.is_(True),
                OrganizationInformationSection.is_archived.is_(False),
                OrganizationInformationSection.audience.in_(audiences),
            )
            .order_by(
                OrganizationInformationSection.display_order.asc(),
                OrganizationInformationSection.id.asc(),
            )
        )
    )
    preferences = database.get(OrganizationDashboardPreference, organization_id)
    profile_data = _profile_data(profile)
    profile_data["is_published"] = profile is not None
    return {
        "organization_id": organization.id,
        "organization_name": organization.name,
        "organization_type": organization.organization_type,
        "organization_timezone": (organization.settings or {}).get("timezone", "UTC"),
        "profile": profile_data,
        "contacts": contacts,
        "sections": sections,
        "resident_sections": (
            preferences.resident_sections
            if preferences is not None
            else ["overview", "contacts", "facilities", "policies", "resident_info", "faqs"]
        ),
    }


def management_information(
    database: Session, organization_id: int, user: User
) -> dict[str, object]:
    _, organization = _member(database, organization_id, user, manager=True)
    profile = database.scalar(
        select(OrganizationProfile).where(
            OrganizationProfile.organization_id == organization_id
        )
    )
    contacts = list(
        database.scalars(
            select(OrganizationContact)
            .where(OrganizationContact.organization_id == organization_id)
            .order_by(
                OrganizationContact.display_order.asc(), OrganizationContact.id.asc()
            )
        )
    )
    sections = list(
        database.scalars(
            select(OrganizationInformationSection)
            .where(OrganizationInformationSection.organization_id == organization_id)
            .order_by(
                OrganizationInformationSection.display_order.asc(),
                OrganizationInformationSection.id.asc(),
            )
        )
    )
    preferences = database.get(OrganizationDashboardPreference, organization_id)
    return {
        "organization_id": organization.id,
        "organization_name": organization.name,
        "organization_type": organization.organization_type,
        "organization_timezone": (organization.settings or {}).get("timezone", "UTC"),
        "profile": _profile_data(profile),
        "contacts": contacts,
        "sections": sections,
        "resident_sections": (
            preferences.resident_sections
            if preferences is not None
            else ["overview", "contacts", "facilities", "policies", "resident_info", "faqs"]
        ),
        "manager_widgets": (
            preferences.manager_widgets
            if preferences is not None
            else ["maintenance", "bookings", "spaces", "information"]
        ),
    }


def update_profile(
    database: Session,
    organization_id: int,
    user: User,
    request: OrganizationProfilePatch,
) -> OrganizationProfile:
    _member(database, organization_id, user, manager=True)
    profile = database.scalar(
        select(OrganizationProfile).where(
            OrganizationProfile.organization_id == organization_id
        )
    )
    if profile is None:
        profile = OrganizationProfile(organization_id=organization_id)
        database.add(profile)
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    _save(database)
    database.refresh(profile)
    return profile


def create_contact(
    database: Session,
    organization_id: int,
    user: User,
    request: OrganizationContactCreate,
) -> OrganizationContact:
    _member(database, organization_id, user, manager=True)
    contact = OrganizationContact(organization_id=organization_id, **request.model_dump())
    database.add(contact)
    _save(database)
    database.refresh(contact)
    return contact


def update_contact(
    database: Session,
    organization_id: int,
    contact_id: int,
    user: User,
    request: OrganizationContactPatch,
) -> OrganizationContact:
    _member(database, organization_id, user, manager=True)
    contact = database.scalar(
        select(OrganizationContact).where(
            OrganizationContact.organization_id == organization_id,
            OrganizationContact.id == contact_id,
        )
    )
    if contact is None:
        raise InformationNotFound
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(contact, field, value)
    _save(database)
    database.refresh(contact)
    return contact


def create_section(
    database: Session,
    organization_id: int,
    user: User,
    request: OrganizationInformationSectionCreate,
) -> OrganizationInformationSection:
    _member(database, organization_id, user, manager=True)
    section = OrganizationInformationSection(
        organization_id=organization_id, **request.model_dump()
    )
    database.add(section)
    _save(database)
    database.refresh(section)
    return section


def update_section(
    database: Session,
    organization_id: int,
    section_id: int,
    user: User,
    request: OrganizationInformationSectionPatch,
) -> OrganizationInformationSection:
    _member(database, organization_id, user, manager=True)
    section = database.scalar(
        select(OrganizationInformationSection).where(
            OrganizationInformationSection.organization_id == organization_id,
            OrganizationInformationSection.id == section_id,
        )
    )
    if section is None:
        raise InformationNotFound
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(section, field, value)
    _save(database)
    database.refresh(section)
    return section


def update_dashboard_preferences(
    database: Session,
    organization_id: int,
    user: User,
    request: DashboardPreferencePatch,
) -> OrganizationDashboardPreference:
    _member(database, organization_id, user, manager=True)
    preferences = _ensure_preferences(database, organization_id)
    preferences.manager_widgets = [str(item) for item in request.manager_widgets]
    preferences.resident_sections = [str(item) for item in request.resident_sections]
    _save(database)
    database.refresh(preferences)
    return preferences


def delete_contact(
    database: Session,
    organization_id: int,
    contact_id: int,
    user: User,
) -> None:
    _member(database, organization_id, user, manager=True)
    contact = database.scalar(
        select(OrganizationContact).where(
            OrganizationContact.organization_id == organization_id,
            OrganizationContact.id == contact_id,
        )
    )
    if contact is None:
        raise InformationNotFound
    database.delete(contact)
    _save(database)


def publish_information(
    database: Session,
    organization_id: int,
    user: User,
    *,
    publish: bool,
) -> dict[str, object]:
    _member(database, organization_id, user, manager=True)
    profile = database.scalar(
        select(OrganizationProfile).where(
            OrganizationProfile.organization_id == organization_id
        )
    )
    if profile is None:
        profile = OrganizationProfile(organization_id=organization_id)
        database.add(profile)
    profile.is_published = publish
    if publish:
        # Publish all non-archived contacts and sections atomically
        contacts = list(
            database.scalars(
                select(OrganizationContact).where(
                    OrganizationContact.organization_id == organization_id,
                    OrganizationContact.is_archived.is_(False),
                )
            )
        )
        for contact in contacts:
            contact.is_published = True
        sections = list(
            database.scalars(
                select(OrganizationInformationSection).where(
                    OrganizationInformationSection.organization_id == organization_id,
                    OrganizationInformationSection.is_archived.is_(False),
                )
            )
        )
        for section in sections:
            section.is_published = True
    _save(database)
    return management_information(database, organization_id, user)
