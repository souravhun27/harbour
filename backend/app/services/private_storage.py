from pathlib import Path, PurePosixPath, PureWindowsPath
import logging
import os

from app.core.config import settings


logger = logging.getLogger("harbour.storage")


class StorageError(Exception):
    pass


def storage_path(storage_key: str) -> Path:
    if (
        not storage_key
        or PurePosixPath(storage_key).is_absolute()
        or PureWindowsPath(storage_key).is_absolute()
        or "\\" in storage_key
        or ":" in storage_key
    ):
        raise StorageError("Stored file reference is invalid")
    parts = storage_key.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise StorageError("Stored file reference is invalid")

    root = settings.storage_dir.expanduser().resolve()
    target = root.joinpath(*parts).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise StorageError("Stored file reference is invalid") from exc
    return target


def ensure_private_parent(storage_key: str) -> Path:
    target = storage_path(storage_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        root = settings.storage_dir.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        root.chmod(0o700)
        parent = target.parent
        while parent != root:
            parent.chmod(0o700)
            parent = parent.parent
    return target


# ---------------------------------------------------------------- database copy
# Free hosts (Render) wipe the disk on every restart. When the app runs on a
# real database (PostgreSQL), every stored file is also copied into the
# stored_files table and restored from there if its disk copy has vanished.


def database_copy_enabled() -> bool:
    if settings.store_files_in_database is not None:
        return settings.store_files_in_database
    return not settings.uses_sqlite


def _session():
    from app.db.session import SessionLocal

    return SessionLocal()


def keep_database_copy(storage_key: str, content: bytes | None = None) -> None:
    """Copy a stored file into the database (reads it from disk if not given)."""
    if not database_copy_enabled():
        return
    from app.db.models import StoredFile

    try:
        data = content if content is not None else storage_path(storage_key).read_bytes()
        with _session() as database:
            row = database.get(StoredFile, storage_key)
            if row is None:
                database.add(StoredFile(storage_key=storage_key, content=data, size_bytes=len(data)))
            else:
                row.content, row.size_bytes = data, len(data)
            database.commit()
    except Exception:  # never fail an upload because the backup copy failed
        logger.exception("Could not keep a database copy of a stored file")


def readable_path(storage_key: str) -> Path:
    """Path to a stored file, restoring it from the database copy if the disk lost it."""
    target = storage_path(storage_key)
    if target.is_file() or not database_copy_enabled():
        return target
    from app.db.models import StoredFile

    try:
        with _session() as database:
            row = database.get(StoredFile, storage_key)
            content = bytes(row.content) if row is not None else None
    except Exception:
        logger.exception("Could not read the database copy of a stored file")
        return target
    if content is None:
        return target
    ensure_private_parent(storage_key)
    target.write_bytes(content)
    if os.name != "nt":
        target.chmod(0o600)
    logger.info("Restored a stored file from its database copy")
    return target


def _drop_database_copy(storage_key: str) -> None:
    if not database_copy_enabled():
        return
    from app.db.models import StoredFile

    try:
        with _session() as database:
            row = database.get(StoredFile, storage_key)
            if row is not None:
                database.delete(row)
                database.commit()
    except Exception:
        logger.exception("Could not remove the database copy of a stored file")


def write_private_file(storage_key: str, content: bytes) -> Path:
    target = ensure_private_parent(storage_key)
    created = False
    try:
        if target.exists():
            raise StorageError("Storage identifier collision")
        with target.open("xb") as destination:
            created = True
            destination.write(content)
            destination.flush()
        if target.is_symlink():
            target.unlink(missing_ok=True)
            raise StorageError("Storage target is invalid")
        if os.name != "nt":
            target.chmod(0o600)
        keep_database_copy(storage_key, content)
        return target
    except StorageError:
        raise
    except OSError as exc:
        if created:
            target.unlink(missing_ok=True)
        raise StorageError("Private file storage is unavailable") from exc


def remove_private_file(storage_key: str) -> None:
    path = storage_path(storage_key)
    _drop_database_copy(storage_key)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise StorageError("Private file cleanup failed") from exc
