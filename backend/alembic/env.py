from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool

from app.core.config import settings
from app.db.base import Base, UTCDateTime
from app.db.models import (  # noqa: F401
    Announcement,
    Asset,
    AuditLog,
    FileMetadata,
    MaintenanceAssignment,
    MaintenanceRequest,
    MaintenanceRequestStatusHistory,
    Notification,
    Organization,
    OrganizationContact,
    OrganizationDashboardPreference,
    OrganizationInformationSection,
    OrganizationProfile,
    OrganizationMembership,
    QRReference,
    Room,
    RoomBooking,
    RoomBookingStatusHistory,
    User,
    WorkNote,
)
from app.db.session import build_engine


config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    if type_ == "type" and isinstance(obj, UTCDateTime):
        autogen_context.imports.add("from app.db.base import UTCDateTime")
        return "UTCDateTime()"
    return False


def run_migrations_offline() -> None:
    database_url = config.attributes.get("database_url", settings.database_url)
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=database_url.startswith("sqlite"),
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    database_url = config.attributes.get("database_url", settings.database_url)
    connectable = build_engine(database_url)
    try:
        with connectable.connect() as connection:
            is_sqlite = connection.dialect.name == "sqlite"
            if is_sqlite:
                # SQLite rebuilds tables for most ALTERs ("batch" mode). Dropping a
                # table that other tables reference fails while foreign keys are
                # enforced, so disable enforcement for the migration run and verify
                # integrity explicitly afterwards. The PRAGMA must be issued
                # outside a transaction to take effect.
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                connection.commit()
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                render_as_batch=connection.dialect.name == "sqlite",
                render_item=render_item,
            )
            with context.begin_transaction():
                context.run_migrations()
            if is_sqlite:
                violations = connection.exec_driver_sql(
                    "PRAGMA foreign_key_check"
                ).fetchall()
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()
                if violations:
                    raise RuntimeError(
                        "Migration left foreign key violations: "
                        + ", ".join(str(tuple(row)) for row in violations[:10])
                    )
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
