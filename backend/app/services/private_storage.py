from pathlib import Path, PurePosixPath, PureWindowsPath
import os

from app.core.config import settings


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
        return target
    except StorageError:
        raise
    except OSError as exc:
        if created:
            target.unlink(missing_ok=True)
        raise StorageError("Private file storage is unavailable") from exc


def remove_private_file(storage_key: str) -> None:
    path = storage_path(storage_key)
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise StorageError("Private file cleanup failed") from exc
