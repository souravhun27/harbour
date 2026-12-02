"""Uploaded files survive a wiped disk by keeping a database copy."""

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.models import StoredFile
from app.db.session import build_engine
from app.services import private_storage


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'files.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage")
    monkeypatch.setattr(settings, "store_files_in_database", True)
    monkeypatch.setattr(private_storage, "_session", factory)
    yield factory
    engine.dispose()


def test_file_is_restored_after_the_disk_is_wiped(mirror):
    key = "maintenance/1/photo.jpg"
    path = private_storage.write_private_file(key, b"jpeg-bytes")
    with mirror() as database:
        assert database.get(StoredFile, key).content == b"jpeg-bytes"

    path.unlink()  # what a Render restart does
    restored = private_storage.readable_path(key)
    assert restored.read_bytes() == b"jpeg-bytes"

    private_storage.remove_private_file(key)
    assert not restored.exists()
    with mirror() as database:
        assert database.get(StoredFile, key) is None


def test_missing_everywhere_stays_missing(mirror):
    assert not private_storage.readable_path("qr/9/none.png").exists()


def test_copies_are_off_for_sqlite_by_default(monkeypatch):
    monkeypatch.setattr(settings, "store_files_in_database", None)
    monkeypatch.setattr(settings, "database_url", "sqlite:///x.db")
    assert private_storage.database_copy_enabled() is False
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg2://u:p@h/db")
    assert private_storage.database_copy_enabled() is True
