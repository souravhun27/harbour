"""Custom information fields: safe typed values with audience visibility."""
import re
from datetime import date
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import InformationFieldDefinition, InformationFieldValue, User
from app.services.experience import (
    ExperienceForbidden,
    ExperienceInvalid,
    ExperienceNotFound,
    _active_membership,
)
from app.services.organization_information import audiences_for_role

FIELD_TYPES = ("SHORT_TEXT", "LONG_TEXT", "PHONE", "EMAIL", "URL", "BOOLEAN", "DATE")


def normalize_value(field_type: str, raw: str) -> str:
    value = raw.strip()
    if field_type == "SHORT_TEXT":
        if len(value) > 200:
            raise ExperienceInvalid("Use 200 characters or fewer.")
    elif field_type == "LONG_TEXT":
        if len(value) > 4000:
            raise ExperienceInvalid("Use 4000 characters or fewer.")
    elif field_type == "PHONE":
        digits = [c for c in value if c.isdigit()]
        if not 7 <= len(digits) <= 15 or any(c not in "+0123456789().- " for c in value):
            raise ExperienceInvalid("Enter a phone number with 7 to 15 digits.")
    elif field_type == "EMAIL":
        if len(value) > 320 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ExperienceInvalid("Enter a valid email address.")
        value = value.lower()
    elif field_type == "URL":
        try:
            parsed = urlsplit(value)
            ok = (
                parsed.scheme in {"http", "https"}
                and parsed.hostname
                and parsed.username is None
                and parsed.password is None
                and len(value) <= 500
            )
        except ValueError:
            ok = False
        if not ok:
            raise ExperienceInvalid("Enter a web address starting with http or https.")
    elif field_type == "BOOLEAN":
        if value.lower() not in {"true", "false"}:
            raise ExperienceInvalid("Choose yes or no.")
        value = value.lower()
    elif field_type == "DATE":
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ExperienceInvalid("Enter a date as YYYY-MM-DD.") from exc
    return value


def _definition(database: Session, organization_id: int, field_id: int) -> InformationFieldDefinition:
    field = database.scalar(
        select(InformationFieldDefinition).where(
            InformationFieldDefinition.organization_id == organization_id,
            InformationFieldDefinition.id == field_id,
        )
    )
    if field is None:
        raise ExperienceNotFound
    return field


def _view(field: InformationFieldDefinition, value: str | None) -> dict:
    return {
        "id": field.id,
        "key": field.key,
        "label": field.label,
        "description": field.description,
        "field_type": field.field_type,
        "is_required": field.is_required,
        "audience": field.audience,
        "display_order": field.display_order,
        "is_archived": field.is_archived,
        "value": value,
        "missing_required": field.is_required and not value and not field.is_archived,
    }


def _values(database: Session, organization_id: int) -> dict[int, str]:
    return {
        row.field_id: row.value
        for row in database.scalars(
            select(InformationFieldValue).where(
                InformationFieldValue.organization_id == organization_id
            )
        )
    }


def list_for_manager(database: Session, organization_id: int, actor: User) -> list[dict]:
    _active_membership(database, organization_id, actor, manager=True)
    values = _values(database, organization_id)
    fields = database.scalars(
        select(InformationFieldDefinition)
        .where(InformationFieldDefinition.organization_id == organization_id)
        .order_by(InformationFieldDefinition.display_order, InformationFieldDefinition.id)
    )
    return [_view(field, values.get(field.id)) for field in fields]


def list_for_member(database: Session, organization_id: int, user: User) -> list[dict]:
    membership, _ = _active_membership(database, organization_id, user)
    values = _values(database, organization_id)
    fields = database.scalars(
        select(InformationFieldDefinition)
        .where(
            InformationFieldDefinition.organization_id == organization_id,
            InformationFieldDefinition.is_archived.is_(False),
            InformationFieldDefinition.audience.in_(audiences_for_role(membership.role)),
        )
        .order_by(InformationFieldDefinition.display_order, InformationFieldDefinition.id)
    )
    return [
        _view(field, values[field.id])
        for field in fields
        if field.id in values and values[field.id] != ""
    ]


def create_field(database: Session, organization_id: int, actor: User, data: dict) -> dict:
    _active_membership(database, organization_id, actor, manager=True)
    field = InformationFieldDefinition(organization_id=organization_id, **data)
    database.add(field)
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise ExperienceInvalid("A field with that key already exists.") from exc
    return _view(field, None)


def update_field(
    database: Session, organization_id: int, actor: User, field_id: int, changes: dict
) -> dict:
    _active_membership(database, organization_id, actor, manager=True)
    field = _definition(database, organization_id, field_id)
    for name, value in changes.items():
        setattr(field, name, value)
    database.commit()
    return _view(field, _values(database, organization_id).get(field.id))


def set_value(
    database: Session, organization_id: int, actor: User, field_id: int, raw: str | None
) -> dict:
    _active_membership(database, organization_id, actor, manager=True)
    field = _definition(database, organization_id, field_id)
    if field.is_archived:
        raise ExperienceInvalid("Restore the field before changing its value.")
    existing = database.scalar(
        select(InformationFieldValue).where(
            InformationFieldValue.organization_id == organization_id,
            InformationFieldValue.field_id == field_id,
        )
    )
    cleaned = (raw or "").strip()
    if not cleaned:
        if field.is_required:
            raise ExperienceInvalid("This field is required.")
        if existing is not None:
            database.delete(existing)
            database.commit()
        return _view(field, None)
    cleaned = normalize_value(field.field_type, cleaned)
    if existing is None:
        database.add(
            InformationFieldValue(organization_id=organization_id, field_id=field_id, value=cleaned)
        )
    else:
        existing.value = cleaned
    database.commit()
    return _view(field, cleaned)
