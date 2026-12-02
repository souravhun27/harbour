"""Organization-specific dashboards: presets, layouts and personal preferences.

Layouts only choose which registered widgets are shown and in what order.
They never grant access: every widget declares the roles that may use it and
the effective dashboard is always filtered by the viewer's membership role.
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.enums import MANAGEMENT_ROLES, MembershipRole, MembershipStatus, OrganizationType
from app.db.models import (
    DashboardLayout,
    Organization,
    OrganizationExperienceConfig,
    OrganizationMembership,
    User,
    UserDashboardPreference,
)


class ExperienceNotFound(Exception):
    pass


class ExperienceForbidden(Exception):
    pass


class ExperienceInvalid(Exception):
    pass


ROLES = ("RESIDENT", "STAFF", "MANAGER")

# Every widget is backed by a real feature already in the product.
WIDGETS: dict[str, dict] = {
    "maintenance": {
        "label": "Maintenance",
        "description": "Submit, assign and track maintenance requests.",
        "roles": ("RESIDENT", "STAFF", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app",
    },
    "buildings": {
        "label": "Buildings",
        "description": "Property buildings, floors and room directory.",
        "roles": ("RESIDENT", "STAFF", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/buildings",
    },
    "spaces": {
        "label": "Spaces & bookings",
        "description": "Shared spaces and rooms directory.",
        "roles": ("RESIDENT", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/spaces",
    },
    "bookings": {
        "label": "Bookings",
        "description": "Reserve and review shared-space bookings.",
        "roles": ("RESIDENT",),
        "path": "/app/spaces#bookings",
    },
    "information": {
        "label": "Building information",
        "description": "Building profile, contacts and custom details.",
        "roles": ("RESIDENT", "STAFF", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/information",
    },
    "announcements": {
        "label": "Announcements",
        "description": "Messages published by management.",
        "roles": ("RESIDENT", "STAFF", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/announcements",
    },
    "announcements_manage": {
        "label": "Manage announcements",
        "description": "Create, publish, pin, and broadcast notices to residents and staff.",
        "roles": ("MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/announcements/manage",
    },
    "conversations": {
        "label": "Messages",
        "description": "Private conversations between residents and management.",
        "roles": ("RESIDENT", "MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/messages",
    },
    "members": {
        "label": "Members",
        "description": "Members and invitations.",
        "roles": ("MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/members",
    },
    "qr_codes": {
        "label": "Room and asset QR codes",
        "description": "Generate, inspect, and print QR codes for rooms, assets, and quick reporting.",
        "roles": ("MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/qr-codes",
    },
    "dashboard_settings": {
        "label": "Dashboard & Experience",
        "description": "Configure resident experience, dashboard layouts, presets, and personal view.",
        "roles": ("MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/settings/dashboard",
    },
    "analytics": {
        "label": "Analytics",
        "description": "Track maintenance volume, resolution speeds, space occupancy, and operational metrics.",
        "roles": ("MANAGER", "ORGANIZATION_ADMIN"),
        "path": "/app/analytics",
    },
}

PRESETS: dict[str, dict] = {
    "hospitality": {
        "label": "Hospitality",
        "description": "Hotels and serviced stays. Guests get information, messages and requests first.",
        "labels": {"resident_term": "Guest", "maintenance": "Service requests", "conversations": "Front desk", "spaces": "Facilities"},
        "layouts": {
            "RESIDENT": ["information", "conversations", "maintenance", "announcements", "bookings", "spaces", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
    "student_housing": {
        "label": "Student housing / hostel",
        "description": "Hostels and student residences with shared spaces and rules.",
        "labels": {"resident_term": "Student", "maintenance": "Room issues", "spaces": "Common rooms"},
        "layouts": {
            "RESIDENT": ["announcements", "maintenance", "information", "bookings", "conversations", "spaces", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
    "residential": {
        "label": "Residential",
        "description": "Apartment buildings and residential communities.",
        "labels": {"resident_term": "Resident"},
        "layouts": {
            "RESIDENT": ["announcements", "maintenance", "information", "bookings", "conversations", "spaces", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
    "commercial": {
        "label": "Commercial / office",
        "description": "Offices and workspaces focused on facilities and room booking.",
        "labels": {"resident_term": "Tenant", "spaces": "Meeting rooms", "maintenance": "Facilities requests"},
        "layouts": {
            "RESIDENT": ["bookings", "spaces", "maintenance", "announcements", "information", "conversations", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
    "co_living": {
        "label": "Co-living",
        "description": "Shared homes with community life, spaces and bookings.",
        "labels": {"resident_term": "Member", "spaces": "Community spaces"},
        "layouts": {
            "RESIDENT": ["announcements", "bookings", "spaces", "maintenance", "conversations", "information", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
    "other": {
        "label": "Other",
        "description": "A balanced starting point for any other organization.",
        "labels": {},
        "layouts": {
            "RESIDENT": ["announcements", "maintenance", "information", "bookings", "conversations", "spaces", "buildings"],
            "STAFF": ["maintenance", "announcements", "information", "buildings"],
            "MANAGER": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
            "ORGANIZATION_ADMIN": ["maintenance", "buildings", "spaces", "information", "announcements", "announcements_manage", "conversations", "members", "qr_codes", "dashboard_settings", "analytics"],
        },
    },
}

MANAGER_WIDGET_LABELS = {
    "maintenance": "Operations",
    "buildings": "Buildings",
    "spaces": "Spaces & bookings",
    "information": "Building information",
    "announcements": "Announcements",
    "announcements_manage": "Manage announcements",
    "conversations": "Messages",
    "members": "Members and invitations",
    "qr_codes": "Room and asset QR codes",
    "dashboard_settings": "Dashboard & Experience",
    "analytics": "Analytics",
}

MANAGER_WIDGET_CATEGORIES = {
    "maintenance": "OVERVIEW & OPERATIONS",
    "buildings": "PROPERTY & SPACES",
    "spaces": "PROPERTY & SPACES",
    "information": "PROPERTY & SPACES",
    "announcements": "COMMUNICATION",
    "announcements_manage": "COMMUNICATION",
    "conversations": "COMMUNICATION",
    "members": "PEOPLE & ACCESS",
    "qr_codes": "PEOPLE & ACCESS",
    "dashboard_settings": "CONFIGURATION & CUSTOMIZATION",
    "analytics": "CONFIGURATION & CUSTOMIZATION",
}

MANAGER_WIDGET_DESCRIPTIONS = {
    "maintenance": "Review, assign, and track maintenance work orders across the property.",
    "buildings": "Manage property buildings, blocks, floors, and room inventory.",
    "spaces": "Manage shared spaces, common areas, amenity bookings, and reservations.",
    "information": "Configure building profile, emergency contacts, policies, and information hub.",
    "announcements": "View published broadcast notices and official community announcements.",
    "announcements_manage": "Create, publish, pin, and broadcast notices to residents and staff.",
    "conversations": "Direct messaging inquiries and conversations with residents.",
    "members": "Manage member directory, invitations, roles, and user onboarding.",
    "qr_codes": "Generate, inspect, and print QR codes for rooms, assets, and quick-issue reporting.",
    "dashboard_settings": "Configure resident experience, dashboard layouts, presets, and personal view.",
    "analytics": "Track maintenance volume, resolution speeds, space occupancy, and operational metrics.",
}

RESIDENT_DEFAULT_LABELS = {
    "announcements": "Announcements",
    "maintenance": "Room issues",
    "information": "Building information",
    "bookings": "Bookings",
    "conversations": "Messages",
    "spaces": "Common rooms",
    "buildings": "Buildings",
}

RESIDENT_WIDGET_DESCRIPTIONS = {
    "announcements": "Messages published by management.",
    "maintenance": "Submit, assign and track maintenance requests.",
    "information": "Building information, contacts and custom details.",
    "bookings": "Reserve and review shared-space bookings.",
    "conversations": "Private conversations between residents and management.",
    "spaces": "Shared spaces and rooms directory.",
    "buildings": "Property buildings, floors and room directory.",
}

STAFF_WIDGET_LABELS = {
    "maintenance": "Assigned work",
    "announcements": "Announcements",
    "information": "Building information",
    "buildings": "Buildings",
}

STAFF_WIDGET_DESCRIPTIONS = {
    "maintenance": "Submit, assign and track maintenance requests.",
    "announcements": "Messages published by management.",
    "information": "Building information, contacts and custom details.",
    "buildings": "Property buildings, floors and room directory.",
}

LABEL_KEYS = ("resident_term", *WIDGETS)
TYPE_PRESET = {
    OrganizationType.HOTEL: "hospitality",
    OrganizationType.HOSTEL: "student_housing",
    OrganizationType.RESIDENTIAL: "residential",
    OrganizationType.COWORKING: "commercial",
}
MAX_LABEL = 40


# ---------------------------------------------------------------- access
def _active_membership(
    database: Session, organization_id: int, user: User, *, manager: bool = False
) -> tuple[OrganizationMembership, Organization]:
    organization = database.scalar(
        select(Organization).where(
            Organization.id == organization_id, Organization.is_active.is_(True)
        )
    )
    membership = database.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
    )
    if organization is None or membership is None:
        raise ExperienceForbidden
    if manager and membership.role not in MANAGEMENT_ROLES:
        raise ExperienceForbidden
    return membership, organization


HQ_ONLY_WIDGETS = frozenset({"dashboard_settings"})
HQ_ONLY_MESSAGE = (
    "Dashboards are managed by the Harbour team. Contact Harbour support to change them."
)


def _editable_organization(
    database: Session, organization_id: int, actor: User, *, hq: bool
) -> Organization:
    """Only Harbour HQ changes dashboard layouts, labels, features and presets.

    Workspace members (owners and managers included) can still read them.
    """
    if not hq:
        raise ExperienceForbidden(HQ_ONLY_MESSAGE)
    organization = database.scalar(
        select(Organization).where(
            Organization.id == organization_id, Organization.is_active.is_(True)
        )
    )
    if organization is None:
        raise ExperienceNotFound
    return organization


def _audit_hq_change(database: Session, organization_id: int, actor: User, action: str, **details) -> None:
    """HQ actions go to the platform audit log (workspace logs only hold members)."""
    from app.db.models import PlatformAuditLog

    database.add(
        PlatformAuditLog(
            actor_user_id=actor.id,
            action=action,
            entity_type="DASHBOARD_EXPERIENCE",
            entity_id=str(organization_id),
            target_organization_id=organization_id,
            outcome="SUCCESS",
            summary=f"{action.replace('_', ' ').title()} for workspace {organization_id}",
            details=details,
        )
    )


def _role_value(role: str) -> str:
    if role not in ROLES:
        raise ExperienceInvalid("Choose resident, staff, manager or organization admin.")
    return role


# ---------------------------------------------------------------- layouts
def default_layout(preset: str, role: str) -> list[dict]:
    chosen = PRESETS.get(preset, PRESETS["other"])["layouts"][role]
    ordered = chosen + [
        widget for widget in WIDGETS if role in WIDGETS[widget]["roles"] and widget not in chosen
    ]
    return [
        {"widget": widget, "visible": widget in chosen, "title": None} for widget in ordered
    ]


def validate_layout(role: str, sections: list[dict]) -> list[dict]:
    """Strict validation for saved layouts."""
    clean: list[dict] = []
    seen: set[str] = set()
    for item in sections:
        widget = item["widget"]
        if widget not in WIDGETS:
            raise ExperienceInvalid(f"Unknown widget: {widget}")
        if role not in WIDGETS[widget]["roles"]:
            raise ExperienceInvalid(f"{WIDGETS[widget]['label']} is not available to this role.")
        if widget in seen:
            raise ExperienceInvalid("Each widget can appear only once.")
        seen.add(widget)
        clean.append(
            {"widget": widget, "visible": bool(item["visible"]), "title": item.get("title")}
        )
    if not any(item["visible"] for item in clean):
        raise ExperienceInvalid("At least one widget must stay visible.")
    return _merge_missing_widgets(clean, role, set())


def sanitize_layout(
    layout: object, role: str, disabled: set[str]
) -> list[dict]:
    """Lenient recovery: drop anything invalid instead of failing."""
    result: list[dict] = []
    seen: set[str] = set()
    if not isinstance(layout, list):
        return result
    for item in layout:
        if not isinstance(item, dict):
            continue
        widget = item.get("widget")
        if (
            not isinstance(widget, str)
            or widget not in WIDGETS
            or role not in WIDGETS[widget]["roles"]
            or widget in seen
        ):
            continue
        seen.add(widget)
        title = item.get("title")
        result.append(
            {
                "widget": widget,
                "visible": item.get("visible") is True and widget not in disabled,
                "title": title.strip()[:MAX_LABEL]
                if isinstance(title, str) and title.strip()
                else None,
            }
        )
    return result


def _merge_missing_widgets(layout: list[dict], role: str, disabled: set[str]) -> list[dict]:
    """Append widgets the layout does not mention so editors can still list them.

    Omitted widgets are appended *hidden*: a saved layout is the manager's
    explicit choice, so anything left out must not silently appear on dashboards.
    """
    known = {item["widget"] for item in layout}
    result = list(layout)
    for widget, meta in WIDGETS.items():
        if role in meta["roles"] and widget not in known:
            result.append({
                "widget": widget,
                "visible": False,
                "title": None,
            })
    return result


def _clean_labels(labels: object) -> dict[str, str]:
    if not isinstance(labels, dict):
        return {}
    return {
        key: value.strip()
        for key, value in labels.items()
        if key in LABEL_KEYS
        and isinstance(value, str)
        and value.strip()
        and len(value.strip()) <= MAX_LABEL
        and "<" not in value
        and ">" not in value
    }


def validate_labels(labels: dict[str, str | None]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in labels.items():
        if key not in LABEL_KEYS:
            raise ExperienceInvalid(f"Unknown label: {key}")
        if value is None or not value.strip():
            continue
        value = value.strip()
        if len(value) > MAX_LABEL or "<" in value or ">" in value:
            raise ExperienceInvalid("Labels are plain text of up to 40 characters.")
        result[key] = value
    return result


def _config(database: Session, organization: Organization) -> OrganizationExperienceConfig:
    config = database.get(OrganizationExperienceConfig, organization.id)
    if config is None:
        config = OrganizationExperienceConfig(
            organization_id=organization.id,
            preset=TYPE_PRESET.get(organization.organization_type, "other"),
            labels={},
            disabled_features=[],
        )
        database.add(config)
        try:
            database.flush()
        except IntegrityError:
            database.rollback()
            config = database.get(OrganizationExperienceConfig, organization.id)
            if config is None:
                raise
    return config


def _layout_row(database: Session, organization_id: int, role: str, preset: str) -> DashboardLayout:
    row = database.scalar(
        select(DashboardLayout).where(
            DashboardLayout.organization_id == organization_id,
            DashboardLayout.role == role,
        )
    )
    if row is None:
        row = DashboardLayout(
            organization_id=organization_id,
            role=role,
            draft=default_layout(preset, role),
            published=None,
        )
        database.add(row)
        database.flush()
    return row


def _disabled(config: OrganizationExperienceConfig) -> set[str]:
    return {item for item in (config.disabled_features or []) if item in WIDGETS}


def _effective_labels(config: OrganizationExperienceConfig) -> dict[str, str]:
    preset_labels = PRESETS.get(config.preset, PRESETS["other"])["labels"]
    return {**preset_labels, **_clean_labels(config.labels)}


def _section_view(item: dict, labels: dict[str, str], role: str | None = None) -> dict:
    meta = WIDGETS[item["widget"]]
    category = None
    if role in ("MANAGER", "ORGANIZATION_ADMIN"):
        default_label = MANAGER_WIDGET_LABELS.get(item["widget"]) or meta["label"]
        desc = MANAGER_WIDGET_DESCRIPTIONS.get(item["widget"]) or meta["description"]
        category = MANAGER_WIDGET_CATEGORIES.get(item["widget"])
    elif role == "STAFF":
        default_label = STAFF_WIDGET_LABELS.get(item["widget"]) or meta["label"]
        desc = STAFF_WIDGET_DESCRIPTIONS.get(item["widget"]) or meta["description"]
    else:
        default_label = labels.get(item["widget"]) or RESIDENT_DEFAULT_LABELS.get(item["widget"]) or meta["label"]
        desc = RESIDENT_WIDGET_DESCRIPTIONS.get(item["widget"]) or meta["description"]
    return {
        "widget": item["widget"],
        "visible": item["visible"],
        "title": item["title"],
        "label": item["title"] or default_label,
        "description": desc,
        "path": meta["path"],
        "category": category,
    }


# ---------------------------------------------------------------- manager API
def get_experience(database: Session, organization_id: int, actor: User, *, hq: bool = False) -> dict:
    if hq:
        organization = _editable_organization(database, organization_id, actor, hq=True)
    else:
        _, organization = _active_membership(database, organization_id, actor, manager=True)
    config = _config(database, organization)
    labels = _effective_labels(config)
    layouts = {}
    for role in ROLES:
        row = _layout_row(database, organization_id, role, config.preset)
        disabled = _disabled(config)
        draft = _merge_missing_widgets(
            sanitize_layout(row.draft, role, disabled) or default_layout(config.preset, role),
            role,
            disabled,
        )
        published = (
            _merge_missing_widgets(sanitize_layout(row.published, role, disabled), role, disabled)
            if row.published is not None
            else None
        )
        layouts[role] = {
            "version": row.version,
            "published_at": row.published_at,
            "has_unpublished_changes": row.published is None or row.published != row.draft,
            "draft": [_section_view(item, labels, role) for item in draft],
            "published": None
            if published is None
            else [_section_view(item, labels, role) for item in published],
        }
    database.commit()
    return {
        "organization_type": organization.organization_type,
        "preset": config.preset,
        "labels": _clean_labels(config.labels),
        "preset_labels": PRESETS[config.preset]["labels"],
        "disabled_features": sorted(_disabled(config)),
        "layouts": layouts,
        "catalog": catalog(),
    }


def catalog() -> dict:
    return {
        "presets": [
            {"id": key, "label": value["label"], "description": value["description"]}
            for key, value in PRESETS.items()
        ],
        "widgets": [
            {"id": key, "label": value["label"], "description": value["description"], "roles": list(value["roles"])}
            for key, value in WIDGETS.items()
        ],
        "label_keys": list(LABEL_KEYS),
    }


def save_draft(
    database: Session, organization_id: int, actor: User, role: str, sections: list[dict], *, hq: bool = False
) -> dict:
    organization = _editable_organization(database, organization_id, actor, hq=hq)
    role = _role_value(role)
    config = _config(database, organization)
    clean = validate_layout(role, sections)
    row = _layout_row(database, organization_id, role, config.preset)
    row.draft = clean
    _audit_hq_change(database, organization_id, actor, "DASHBOARD_DRAFT_SAVED", role=role)
    database.commit()
    return get_experience(database, organization_id, actor, hq=hq)


def publish_layout(database: Session, organization_id: int, actor: User, role: str, *, hq: bool = False) -> dict:
    organization = _editable_organization(database, organization_id, actor, hq=hq)
    role = _role_value(role)
    config = _config(database, organization)
    row = _layout_row(database, organization_id, role, config.preset)
    clean = validate_layout(role, sanitize_layout(row.draft, role, set()))
    row.draft = clean
    row.published = clean
    row.version += 1
    row.published_at = datetime.now(UTC)
    _audit_hq_change(database, organization_id, actor, "DASHBOARD_PUBLISHED", role=role, version=row.version)
    database.commit()
    return get_experience(database, organization_id, actor, hq=hq)


def reset_layout(database: Session, organization_id: int, actor: User, role: str, *, hq: bool = False) -> dict:
    organization = _editable_organization(database, organization_id, actor, hq=hq)
    role = _role_value(role)
    config = _config(database, organization)
    row = _layout_row(database, organization_id, role, config.preset)
    row.draft = default_layout(config.preset, role)
    row.published = None
    row.version += 1
    row.published_at = None
    _audit_hq_change(database, organization_id, actor, "DASHBOARD_RESET", role=role)
    database.commit()
    return get_experience(database, organization_id, actor, hq=hq)


def update_settings(
    database: Session,
    organization_id: int,
    actor: User,
    *,
    labels: dict[str, str | None] | None,
    disabled_features: list[str] | None,
    hq: bool = False,
) -> dict:
    organization = _editable_organization(database, organization_id, actor, hq=hq)
    config = _config(database, organization)
    if labels is not None:
        config.labels = validate_labels(labels)
    if disabled_features is not None:
        unknown = [item for item in disabled_features if item not in WIDGETS]
        if unknown:
            raise ExperienceInvalid(f"Unknown feature: {unknown[0]}")
        config.disabled_features = sorted(set(disabled_features))
    config.updated_by_user_id = actor.id
    _audit_hq_change(
        database, organization_id, actor, "DASHBOARD_SETTINGS_CHANGED",
        labels=labels is not None, disabled_features=config.disabled_features,
    )
    database.commit()
    return get_experience(database, organization_id, actor, hq=hq)


def change_preset(
    database: Session,
    organization_id: int,
    actor: User,
    *,
    preset: str,
    strategy: str,
    confirm: bool,
    hq: bool = False,
) -> dict:
    """Preview or apply a type change. Information data is never touched."""
    organization = _editable_organization(database, organization_id, actor, hq=hq)
    if preset not in PRESETS:
        raise ExperienceInvalid("Unknown preset.")
    config = _config(database, organization)
    labels = _effective_labels(config)
    changes = []
    for role in ROLES:
        row = _layout_row(database, organization_id, role, config.preset)
        current = [item["widget"] for item in sanitize_layout(row.draft, role, set()) if item["visible"]]
        incoming = PRESETS[preset]["layouts"][role]
        changes.append(
            {
                "role": role,
                "would_add": [widget for widget in incoming if widget not in current],
                "would_hide": [widget for widget in current if widget not in incoming],
            }
        )
    label_changes = {
        key: value
        for key, value in PRESETS[preset]["labels"].items()
        if _clean_labels(config.labels).get(key) not in (None, value)
    }
    summary = {
        "current_preset": config.preset,
        "new_preset": preset,
        "strategy": strategy,
        "applied": False,
        "layout_changes": changes,
        "custom_labels_in_conflict": sorted(label_changes),
        "current_labels": labels,
    }
    if strategy == "preview":
        return summary
    if strategy not in {"keep", "merge", "reset"}:
        raise ExperienceInvalid("Choose keep, merge or reset.")
    if not confirm:
        raise ExperienceInvalid("Confirm the change before applying it.")
    for role in ROLES:
        row = _layout_row(database, organization_id, role, config.preset)
        if strategy == "reset":
            row.draft = default_layout(preset, role)
            row.published = None
            row.version += 1
        elif strategy == "merge":
            existing = sanitize_layout(row.draft, role, set())
            known = {item["widget"] for item in existing}
            for item in default_layout(preset, role):
                if item["widget"] not in known:
                    existing.append(item)
            row.draft = existing
    if strategy == "reset":
        config.labels = {}
    config.preset = preset
    config.updated_by_user_id = actor.id
    _audit_hq_change(database, organization_id, actor, "DASHBOARD_PRESET_CHANGED", preset=preset, strategy=strategy)
    database.commit()
    return {**summary, "applied": True}


# ---------------------------------------------------------------- effective view
def layout_role(role) -> str:
    """Dashboard layouts are shared by owner and co-admins (v2)."""
    value = role.value if hasattr(role, "value") else str(role)
    return "ORGANIZATION_ADMIN" if value == "OWNER" else value


def _effective(
    database: Session, organization: Organization, membership: OrganizationMembership
) -> tuple[list[dict], dict[str, str], OrganizationExperienceConfig]:
    config = _config(database, organization)
    role = layout_role(membership.role)
    disabled = _disabled(config)
    row = database.scalar(
        select(DashboardLayout).where(
            DashboardLayout.organization_id == organization.id,
            DashboardLayout.role == role,
        )
    )
    layout = sanitize_layout(row.published, role, disabled) if row and row.published else []
    if not any(item["visible"] for item in layout):
        layout = sanitize_layout(default_layout(config.preset, role), role, disabled)
    if not any(item["visible"] for item in layout):
        layout = sanitize_layout(default_layout("other", role), role, set())
    layout = _merge_missing_widgets(layout, role, disabled)
    return layout, _effective_labels(config), config


def _apply_personal(layout: list[dict], preference: list | None) -> list[dict]:
    if not preference:
        return layout
    by_widget = {item["widget"]: item for item in layout}
    result: list[dict] = []
    used: set[str] = set()
    for item in preference:
        if not isinstance(item, dict):
            continue
        widget = item.get("widget")
        base = by_widget.get(widget)
        if base is None or widget in used or not base["visible"]:
            continue
        used.add(widget)
        result.append({**base, "visible": item.get("visible") is not False})
    result.extend(item for item in layout if item["widget"] not in used)
    return result if any(item["visible"] for item in result) else layout


def effective_dashboard(database: Session, organization_id: int, user: User) -> dict:
    membership, organization = _active_membership(database, organization_id, user)
    layout, labels, config = _effective(database, organization, membership)
    # The dashboard editor lives in Harbour HQ now, so members never get a link to it.
    layout = [item for item in layout if item["widget"] not in HQ_ONLY_WIDGETS]
    # Personal rearranging was removed: Harbour HQ's published layout is what everyone sees.
    final = layout
    database.commit()
    m_role = layout_role(membership.role)
    return {
        "organization_id": organization_id,
        "role": membership.role,
        "preset": config.preset,
        "labels": labels,
        "sections": [_section_view(item, labels, m_role) for item in final],
        "organization_sections": [_section_view(item, labels, m_role) for item in layout],
        "has_personal_preferences": False,
    }


def save_personal(
    database: Session, organization_id: int, user: User, sections: list[dict]
) -> dict:
    """Personal rearranging was removed: only Harbour HQ changes dashboards."""
    _active_membership(database, organization_id, user)
    raise ExperienceForbidden(HQ_ONLY_MESSAGE)


def reset_personal(database: Session, organization_id: int, user: User) -> dict:
    _active_membership(database, organization_id, user)
    pref = database.scalar(
        select(UserDashboardPreference).where(
            UserDashboardPreference.organization_id == organization_id,
            UserDashboardPreference.user_id == user.id,
        )
    )
    if pref is not None:
        database.delete(pref)
        database.commit()
    return effective_dashboard(database, organization_id, user)
