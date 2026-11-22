#!/usr/bin/env python3
"""Harbour production backup utility.

Backs up database records (online SQLite backup or pg_dump) along with
private file uploads from storage into a timestamped, checksummed tar.gz archive.
"""
from datetime import UTC, datetime
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.engine import make_url

from app.core.config import BACKEND_ROOT, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("harbour.backup")


def compute_sha256(filepath: Path) -> str:
    hasher = hashlib.sha256()
    with filepath.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def create_backup(
    destination_dir: Path | None = None,
    retention_count: int = 14,
) -> tuple[Path, Path]:
    output_dir = destination_dir or (BACKEND_ROOT.parent / "backups")
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    archive_name = f"harbour_backup_{timestamp}.tar.gz"
    final_archive_path = output_dir / archive_name
    checksum_path = output_dir / f"{archive_name}.sha256"

    with tempfile.TemporaryDirectory(prefix="harbour_backup_") as temp_str:
        temp_dir = Path(temp_str)
        manifest: dict[str, object] = {
            "version": "1.0",
            "created_at": datetime.now(UTC).isoformat(),
            "app_title": settings.app_title,
            "app_version": settings.app_version,
        }

        # 1. Database backup
        url = make_url(settings.database_url)
        backend = url.get_backend_name()
        manifest["database_type"] = backend

        if backend == "sqlite":
            db_file = Path(url.database).expanduser().resolve()
            dump_dest = temp_dir / "database.sqlite3"
            if db_file.exists():
                # Safe online backup via sqlite3 backup API
                logger.info("Performing online SQLite backup from %s...", db_file)
                source_conn = sqlite3.connect(db_file)
                dest_conn = sqlite3.connect(dump_dest)
                with dest_conn:
                    source_conn.backup(dest_conn)
                dest_conn.close()
                source_conn.close()
            else:
                logger.warning("Database file %s does not exist; creating empty placeholder", db_file)
                dump_dest.touch()

            manifest["database_file"] = "database.sqlite3"
            manifest["database_sha256"] = compute_sha256(dump_dest)

        elif backend == "postgresql":
            dump_dest = temp_dir / "database.sql"
            logger.info("Executing pg_dump...")
            cmd = ["pg_dump", "--clean", "--if-exists", settings.database_url, "-f", str(dump_dest)]
            subprocess.run(cmd, check=True, capture_output=True)
            manifest["database_file"] = "database.sql"
            manifest["database_sha256"] = compute_sha256(dump_dest)
        else:
            raise NotImplementedError(f"Automated backup for {backend} is not implemented")

        # 2. File storage backup
        storage_source = settings.storage_dir.resolve()
        storage_dest = temp_dir / "storage"
        file_count = 0
        total_storage_bytes = 0

        if storage_source.exists():
            shutil.copytree(storage_source, storage_dest)
            for root, _, files in os.walk(storage_dest):
                for f in files:
                    file_count += 1
                    total_storage_bytes += (Path(root) / f).stat().st_size
        else:
            storage_dest.mkdir(parents=True, exist_ok=True)

        manifest["storage_files_count"] = file_count
        manifest["storage_total_bytes"] = total_storage_bytes

        # Write manifest
        manifest_path = temp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # 3. Create compressed tar archive
        logger.info("Compressing backup archive...")
        with tarfile.open(final_archive_path, "w:gz") as tar:
            for item in temp_dir.iterdir():
                tar.add(item, arcname=item.name)

    # 4. Checksum
    archive_sha = compute_sha256(final_archive_path)
    checksum_path.write_text(f"{archive_sha}  {final_archive_path.name}\n", encoding="utf-8")
    logger.info("Backup created successfully: %s (SHA256: %s)", final_archive_path, archive_sha)

    # 5. Apply retention policy
    _apply_retention(output_dir, retention_count)

    return final_archive_path, checksum_path


def _apply_retention(output_dir: Path, retention_count: int) -> None:
    if retention_count <= 0:
        return
    backups = sorted(output_dir.glob("harbour_backup_*.tar.gz"), key=lambda p: p.stat().st_mtime)
    if len(backups) > retention_count:
        to_delete = backups[:-retention_count]
        for old in to_delete:
            logger.info("Pruning old backup: %s", old.name)
            old.unlink(missing_ok=True)
            sha_file = output_dir / f"{old.name}.sha256"
            sha_file.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a Harbour database and storage backup")
    parser.add_argument("--dest", type=Path, default=None, help="Destination directory for backups")
    parser.add_argument("--retention", type=int, default=14, help="Number of recent backups to keep")
    args = parser.parse_args()

    create_backup(destination_dir=args.dest, retention_count=args.retention)
