from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.session import build_engine


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_fresh_database_migrates_and_reports_current_revision(tmp_path) -> None:
    database_path = tmp_path / "migration-test.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    expected_revision = ScriptDirectory.from_config(config).get_current_head()

    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = build_engine(database_url)
    try:
        inspector = inspect(engine)
        expected_tables = {
            "organizations",
            "users",
            "organization_memberships",
            "rooms",
            "assets",
            "maintenance_requests",
            "maintenance_assignments",
            "maintenance_request_status_history",
            "work_notes",
            "room_bookings",
            "room_booking_status_history",
            "organization_profiles",
            "organization_contacts",
            "organization_information_sections",
            "organization_dashboard_preferences",
            "notifications",
            "announcements",
            "audit_logs",
            "file_metadata",
            "qr_references",
            "alembic_version",
        }
        assert expected_tables.issubset(set(inspector.get_table_names()))
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == expected_revision
    finally:
        engine.dispose()


def test_phase_eleven_migration_preserves_existing_file_and_qr_metadata(
    tmp_path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'phase-eleven-legacy-data.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "a7c2b9103e5f")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('Legacy Phase Eleven', 'legacy-phase-eleven', "
                    "'RESIDENTIAL', 1, '{}')"
                )
            ).lastrowid
            user_id = connection.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, is_active, is_platform_admin) "
                    "VALUES ('legacy-phase11@example.test', 'x', 'Legacy Resident', 1, 0)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:organization_id, :user_id, 'RESIDENT', 'ACTIVE')"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )
            connection.execute(
                text(
                    "INSERT INTO file_metadata "
                    "(organization_id, uploaded_by_user_id, storage_key, "
                    "original_filename, mime_type, size_bytes) "
                    "VALUES (:organization_id, :user_id, 'legacy/receipt.pdf', "
                    "'receipt.pdf', 'application/pdf', 17)"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )
            connection.execute(
                text(
                    "INSERT INTO qr_references "
                    "(organization_id, target_type, target_id, token_hash, is_active, "
                    "created_by_user_id) "
                    "VALUES (:organization_id, 'ROOM', 23, 'legacy-token-hash', 1, :user_id)"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            file_row = connection.execute(
                text(
                    "SELECT storage_key, original_filename, mime_type, size_bytes, "
                    "resource_type, resource_id, checksum_sha256 "
                    "FROM file_metadata"
                )
            ).one()
            qr_row = connection.execute(
                text(
                    "SELECT target_type, target_id, token_hash, is_active, "
                    "image_storage_key FROM qr_references"
                )
            ).one()
        assert file_row == (
            "legacy/receipt.pdf",
            "receipt.pdf",
            "application/pdf",
            17,
            None,
            None,
            None,
        )
        assert qr_row == ("ROOM", 23, "legacy-token-hash", 1, None)
    finally:
        engine.dispose()


def test_migrations_can_be_downgraded_and_reapplied_to_isolated_database(
    tmp_path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    engine = build_engine(database_url)
    try:
        assert "users" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_phase_ten_migration_backfills_legacy_announcement_status(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'announcement-backfill.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "c582bd71f4a9")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active) "
                    "VALUES ('Legacy', 'legacy', 'RESIDENTIAL', 1)"
                )
            ).lastrowid
            user_id = connection.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, is_active, is_platform_admin) "
                    "VALUES ('manager@example.test', 'x', 'Manager', 1, 0)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:organization_id, :user_id, 'MANAGER', 'ACTIVE')"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )
            connection.execute(
                text(
                    "INSERT INTO announcements "
                    "(organization_id, created_by_user_id, title, body, published_at) "
                    "VALUES (:organization_id, :user_id, 'Draft', 'Draft body', NULL), "
                    "(:organization_id, :user_id, 'Published', 'Published body', "
                    "'2026-10-01 10:00:00')"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT status, category, audience, is_pinned "
                    "FROM announcements ORDER BY id"
                )
            ).all()
        assert rows == [
            ("DRAFT", "GENERAL", "ALL", 0),
            ("PUBLISHED", "GENERAL", "ALL", 0),
        ]
    finally:
        engine.dispose()


def test_migrated_schema_rejects_cross_organization_room_reference(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'integrity.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            first_org = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active) "
                    "VALUES ('First', 'first', 'HOSTEL', 1)"
                )
            ).lastrowid
            second_org = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active) "
                    "VALUES ('Second', 'second', 'HOSTEL', 1)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, is_active) "
                    "VALUES ('one@example.com', 'x', 'One', 1), "
                    "('two@example.com', 'x', 'Two', 1)"
                )
            )
            first_user, second_user = connection.execute(
                text("SELECT id FROM users ORDER BY id")
            ).scalars().all()
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:first_org, :first_user, 'RESIDENT', 'ACTIVE'), "
                    "(:second_org, :second_user, 'RESIDENT', 'ACTIVE')"
                ),
                {
                    "first_org": first_org,
                    "first_user": first_user,
                    "second_org": second_org,
                    "second_user": second_user,
                },
            )
            second_room = connection.execute(
                text(
                    "INSERT INTO rooms "
                    "(organization_id, name, room_type, amenities, is_bookable, is_active) "
                    "VALUES (:org_id, 'Room B', 'STUDY', '[]', 0, 1)"
                ),
                {"org_id": second_org},
            ).lastrowid
            connection.commit()

            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO assets "
                        "(organization_id, room_id, name, asset_type, asset_status) "
                        "VALUES (:org_id, :room_id, 'Fan', 'EQUIPMENT', 'ACTIVE')"
                    ),
                    {"org_id": first_org, "room_id": second_room},
                )
            connection.rollback()
    finally:
        engine.dispose()


def test_migration_installs_case_insensitive_email_unique_index(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'email-index.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, is_active) "
                    "VALUES ('person@example.com', 'x', 'Person', 1)"
                )
            )
            connection.commit()
            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO users "
                        "(email, password_hash, full_name, is_active) "
                        "VALUES ('PERSON@EXAMPLE.COM', 'x', 'Duplicate', 1)"
                    )
                )
            connection.rollback()
    finally:
        engine.dispose()


def test_platform_admin_flag_is_added_with_safe_false_default(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'platform-admin.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, is_active) "
                    "VALUES ('legacy@example.com', 'x', 'Legacy', 1)"
                )
            )
            value = connection.scalar(
                text(
                    "SELECT is_platform_admin FROM users "
                    "WHERE email = 'legacy@example.com'"
                )
            )
        assert value == 0
    finally:
        engine.dispose()


def test_organization_settings_migration_defaults_existing_rows(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'organization-settings.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "4a91c6ef0d32")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active) "
                    "VALUES ('Existing', 'existing', 'RESIDENTIAL', 1)"
                )
            )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            settings_json = connection.scalar(
                text("SELECT settings FROM organizations WHERE slug = 'existing'")
            )
        assert settings_json == "{}"
    finally:
        engine.dispose()


def test_maintenance_history_migration_backfills_existing_request_status(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'maintenance-history.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "78bd12a04f63")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('History Org', 'history-org', 'RESIDENTIAL', 1, '{}')"
                )
            ).lastrowid
            user_id = connection.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, is_active, is_platform_admin) "
                    "VALUES ('history@example.test', 'fake', 'History Resident', 1, 0)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:organization_id, :user_id, 'RESIDENT', 'ACTIVE')"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            )
            request_id = connection.execute(
                text(
                    "INSERT INTO maintenance_requests "
                    "(organization_id, created_by, title, description, category, "
                    "priority, status, created_at, updated_at) "
                    "VALUES (:organization_id, :user_id, 'Existing issue', 'Known issue', "
                    "'OTHER', 'HIGH', 'ON_HOLD', '2026-01-02 03:04:05', "
                    "'2026-01-02 03:04:05')"
                ),
                {"organization_id": organization_id, "user_id": user_id},
            ).lastrowid

        command.upgrade(config, "head")
        with engine.connect() as connection:
            history = connection.execute(
                text(
                    "SELECT previous_status, new_status, actor_user_id, note "
                    "FROM maintenance_request_status_history "
                    "WHERE maintenance_request_id = :request_id"
                ),
                {"request_id": request_id},
            ).one()
        assert history.previous_status is None
        assert history.new_status == "ON_HOLD"
        assert history.actor_user_id == user_id
        assert "snapshot" in history.note.lower()
    finally:
        engine.dispose()


def test_booking_history_migration_backfills_status_and_scopes_reviewers(
    tmp_path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'booking-history.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "9f12a0c6d4b7")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('Booking Org', 'booking-org', 'RESIDENTIAL', 1, '{}')"
                )
            ).lastrowid
            other_organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('Other Booking Org', 'other-booking-org', "
                    "'RESIDENTIAL', 1, '{}')"
                )
            ).lastrowid
            resident_id = connection.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, is_active) "
                    "VALUES ('booking-resident@example.test', 'x', 'Resident', 1)"
                )
            ).lastrowid
            foreign_manager_id = connection.execute(
                text(
                    "INSERT INTO users (email, password_hash, full_name, is_active) "
                    "VALUES ('booking-manager@example.test', 'x', 'Manager', 1)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:organization_id, :resident_id, 'RESIDENT', 'ACTIVE'), "
                    "(:other_organization_id, :manager_id, 'MANAGER', 'ACTIVE')"
                ),
                {
                    "organization_id": organization_id,
                    "resident_id": resident_id,
                    "other_organization_id": other_organization_id,
                    "manager_id": foreign_manager_id,
                },
            )
            room_id = connection.execute(
                text(
                    "INSERT INTO rooms "
                    "(organization_id, name, room_type, amenities, is_bookable, is_active) "
                    "VALUES (:organization_id, 'Study room', 'STUDY', '[]', 1, 1)"
                ),
                {"organization_id": organization_id},
            ).lastrowid
            booking_id = connection.execute(
                text(
                    "INSERT INTO room_bookings "
                    "(organization_id, room_id, booked_by_user_id, start_at, end_at, "
                    "status, created_at, updated_at) "
                    "VALUES (:organization_id, :room_id, :resident_id, "
                    "'2030-01-01 10:00:00', '2030-01-01 11:00:00', "
                    "'PENDING', '2026-10-14 04:00:00', '2026-10-14 04:00:00')"
                ),
                {
                    "organization_id": organization_id,
                    "room_id": room_id,
                    "resident_id": resident_id,
                },
            ).lastrowid

        command.upgrade(config, "head")
        with engine.connect() as connection:
            history = connection.execute(
                text(
                    "SELECT previous_status, new_status, actor_user_id, note "
                    "FROM room_booking_status_history WHERE booking_id = :booking_id"
                ),
                {"booking_id": booking_id},
            ).one()
        assert history.previous_status is None
        assert history.new_status == "PENDING"
        assert history.actor_user_id == resident_id
        assert "snapshot" in history.note.lower()

        with engine.connect() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(
                    text(
                        "UPDATE room_bookings SET reviewed_by_user_id = :reviewer_id "
                        "WHERE id = :booking_id"
                    ),
                    {"reviewer_id": foreign_manager_id, "booking_id": booking_id},
                )
    finally:
        engine.dispose()


def test_phase_thirteen_migration_preserves_data_and_enforces_pending_uniqueness(
    tmp_path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'phase-thirteen.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "d31f8b72c4a6")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('Legacy Thirteen', 'legacy-thirteen', 'RESIDENTIAL', 1, '{}')"
                )
            ).lastrowid
            user_id = connection.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, is_active, is_platform_admin) "
                    "VALUES ('legacy13@example.test', 'x', 'Legacy', 1, 0)"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_memberships "
                    "(organization_id, user_id, role, status) "
                    "VALUES (:o, :u, 'MANAGER', 'ACTIVE')"
                ),
                {"o": organization_id, "u": user_id},
            )

        command.upgrade(config, "head")
        insert = text(
            "INSERT INTO organization_invitations "
            "(organization_id, email, role, status, token_hash, invited_by_user_id, expires_at) "
            "VALUES (:o, :e, 'RESIDENT', :s, :h, :u, '2099-01-01 00:00:00')"
        )
        with engine.begin() as connection:
            assert connection.scalar(text("SELECT COUNT(*) FROM organization_memberships")) == 1
            connection.execute(
                insert, {"o": organization_id, "e": "a@example.test", "s": "PENDING", "h": "h1", "u": user_id}
            )
            connection.execute(
                insert, {"o": organization_id, "e": "a@example.test", "s": "REVOKED", "h": "h2", "u": user_id}
            )
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(
                    insert,
                    {"o": organization_id, "e": "a@example.test", "s": "PENDING", "h": "h3", "u": user_id},
                )

        command.downgrade(config, "d31f8b72c4a6")
        assert "organization_invitations" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT COUNT(*) FROM users")) == 1
    finally:
        engine.dispose()


def test_phase_fourteen_migration_preserves_contacts_and_widens_categories(
    tmp_path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'phase-fourteen.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "e5a8c1f09b72")

    engine = build_engine(database_url)
    try:
        with engine.begin() as connection:
            organization_id = connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(name, slug, organization_type, is_active, settings) "
                    "VALUES ('Legacy Fourteen', 'legacy-fourteen', 'HOTEL', 1, '{}')"
                )
            ).lastrowid
            connection.execute(
                text(
                    "INSERT INTO organization_contacts "
                    "(organization_id, display_name, category, is_emergency, display_order, "
                    "is_published, is_archived) "
                    "VALUES (:o, 'Front desk', 'RECEPTION', 0, 0, 1, 0)"
                ),
                {"o": organization_id},
            )

        command.upgrade(config, "head")
        insert = text(
            "INSERT INTO organization_contacts "
            "(organization_id, display_name, category, audience, is_emergency, display_order, "
            "is_published, is_archived) "
            "VALUES (:o, 'Clinic', :c, :a, 0, 0, 1, 0)"
        )
        with engine.begin() as connection:
            row = connection.execute(
                text("SELECT display_name, audience FROM organization_contacts")
            ).one()
            assert tuple(row) == ("Front desk", "ALL")
            connection.execute(insert, {"o": organization_id, "c": "MEDICAL", "a": "RESIDENTS"})
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(insert, {"o": organization_id, "c": "MEDICAL", "a": "EVERYONE"})
        names = set(inspect(engine).get_table_names())
        assert {"conversations", "dashboard_layouts", "information_field_definitions"} <= names

        with engine.begin() as connection:
            connection.execute(text("DELETE FROM organization_contacts WHERE category = 'MEDICAL'"))
        command.downgrade(config, "e5a8c1f09b72")
        assert "conversations" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT COUNT(*) FROM organization_contacts")) == 1
    finally:
        engine.dispose()
