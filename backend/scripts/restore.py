#!/usr/bin/env python3
"""Harbour production restore and verification utility.

Verifies archive integrity and restores the database and storage files
into a target destination or an isolated verification directory.
"""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("harbour.restore")


def compute_sha256(filepath: Path) -> str:
    hasher = hashlib.sha256()
    with filepath.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_archive(archive_path: Path) -> dict:
    if not archive_path.is_file():
        raise FileNotFoundError(f"Backup archive not found: {archive_path}")

    # Check companion sha256 file if present
    sha_file = archive_path.parent / f"{archive_path.name}.sha256"
    if sha_file.exists():
        expected_sha = sha_file.read_text(encoding="utf-8").strip().split()[0]
        actual_sha = compute_sha256(archive_path)
        if expected_sha.lower() != actual_sha.lower():
            raise ValueError(
                f"Checksum mismatch for {archive_path.name}! Expected: {expected_sha}, Actual: {actual_sha}"
            )
        logger.info("SHA256 checksum verified: %s", actual_sha)

    # Inspect tar members and manifest
    with tarfile.open(archive_path, "r:gz") as tar:
        manifest_member = tar.getmember("manifest.json")
        f = tar.extractfile(manifest_member)
        if f is None:
            raise ValueError("Archive is missing manifest.json")
        manifest = json.loads(f.read().decode("utf-8"))

    logger.info("Archive manifest verified: %s (version: %s)", manifest.get("created_at"), manifest.get("version"))
    return manifest


def restore_backup(
    archive_path: Path,
    target_db_path: Path,
    target_storage_dir: Path,
    verify_only: bool = False,
) -> dict:
    manifest = verify_archive(archive_path)

    with tempfile.TemporaryDirectory(prefix="harbour_restore_") as temp_str:
        temp_dir = Path(temp_str)
        logger.info("Extracting archive into temporary validation space...")

        with tarfile.open(archive_path, "r:gz") as tar:
            # Defend against directory traversal attacks in tar members
            for member in tar.getmembers():
                dest_path = (temp_dir / member.name).resolve()
                if not str(dest_path).startswith(str(temp_dir.resolve())):
                    raise ValueError(f"Dangerous archive member path detected: {member.name}")
            tar.extractall(temp_dir)

        db_file = temp_dir / manifest["database_file"]
        if not db_file.exists():
            raise FileNotFoundError(f"Database dump {manifest['database_file']} not found in archive")

        # Verify DB file checksum against manifest
        actual_db_sha = compute_sha256(db_file)
        if actual_db_sha != manifest.get("database_sha256"):
            raise ValueError("Restored database file checksum does not match manifest!")

        # Verify SQLite DB can be opened and queried
        if manifest.get("database_type") == "sqlite":
            conn = sqlite3.connect(db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [row[0] for row in cursor.fetchall()]
            logger.info("Restored database contains %d tables: %s", len(tables), tables[:5])
            conn.close()

        storage_extracted = temp_dir / "storage"
        extracted_file_count = 0
        if storage_extracted.exists():
            for _, _, files in os.walk(storage_extracted):
                extracted_file_count += len(files)
        logger.info("Restored storage contains %d files", extracted_file_count)

        if not verify_only:
            logger.info("Applying restored files to live destinations...")
            target_db_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(db_file, target_db_path)

            target_storage_dir.mkdir(parents=True, exist_ok=True)
            if storage_extracted.exists():
                shutil.copytree(storage_extracted, target_storage_dir, dirs_exist_ok=True)
            logger.info("Restore to live targets completed successfully.")
        else:
            logger.info("Verification-only mode completed successfully. No live files modified.")

    return {
        "status": "verified" if verify_only else "restored",
        "manifest": manifest,
        "database_sha256": actual_db_sha,
        "storage_files": extracted_file_count,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify or restore a Harbour backup archive")
    parser.add_argument("archive", type=Path, help="Path to harbour_backup_*.tar.gz")
    parser.add_argument("--db-target", type=Path, default=Path("harbour.db"), help="Target database file path")
    parser.add_argument("--storage-target", type=Path, default=Path("../storage"), help="Target storage directory")
    parser.add_argument("--verify-only", action="store_true", help="Only verify archive integrity without modifying live files")
    args = parser.parse_args()

    restore_backup(
        archive_path=args.archive,
        target_db_path=args.db_target,
        target_storage_dir=args.storage_target,
        verify_only=args.verify_only,
    )
