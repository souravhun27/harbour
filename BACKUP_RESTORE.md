# Harbour Backup & Disaster Recovery Guide

This document defines the standard operating procedures (SOP) for automated backups, integrity verification, and recovery for Harbour.

---

## 1. Scope & Strategy

A reliable backup must preserve both:
1. **Application Data**: Relational database records (organizations, users, spaces, maintenance tickets, bookings, messages, audit logs).
2. **Persistent Storage**: Uploaded maintenance attachments, building files, and generated QR codes.

Harbour bundles both into an atomic, timestamped, checksummed `.tar.gz` archive containing:
- `database.sqlite` (or `database.sql` for PostgreSQL).
- `storage/` directory with all file assets.
- `manifest.json` containing metadata, timestamp, file counts, and database SHA-256 hash.
- Companion `.sha256` checksum file generated alongside each archive.

---

## 2. Automated Backup Execution

### Command-Line Execution
Run the backup script directly or via a scheduled cron job:

```bash
cd /opt/harbour/backend
python scripts/backup.py --destination /opt/harbour/backups --retention 14
```

### Options:
- `--destination <path>`: Directory where backup archives are written (defaults to `../backups`).
- `--retention <count>`: Number of backup archives to keep. Older archives are automatically pruned (defaults to 14).

### Automated Cron Job
Add the following line to `/etc/cron.d/harbour-backup` for daily execution at 02:00 UTC:

```cron
0 2 * * * harbour cd /opt/harbour/backend && /opt/harbour/backend/.venv/bin/python scripts/backup.py --destination /opt/harbour/backups --retention 30 >> /var/log/harbour-backup.log 2>&1
```

---

## 3. Backup Integrity Verification

Never assume a backup is valid until it has been verified.

Run the restore tool in `--verify-only` mode:

```bash
python scripts/restore.py /opt/harbour/backups/harbour_backup_YYYYMMDD_HHMMSS.tar.gz --verify-only
```

### What `--verify-only` checks:
1. Calculates the actual SHA-256 checksum of the archive and compares it with `.sha256`.
2. Inspects archive contents for directory traversal vulnerabilities (`tar-slip`).
3. Extracts archive into a temporary sandbox.
4. Confirms `manifest.json` is present and valid.
5. Verifies database file SHA-256 against the recorded hash in the manifest.
6. Connects to the extracted database and verifies table schema integrity and table counts.
7. Verifies storage file counts.
8. **Modifies no live files.**

---

## 4. Disaster Recovery Procedure

### Scenario A: Full Host Recovery / Clean Re-installation
1. Provision target host with Docker or Python runtime.
2. Clone repository and set up environment `.env`.
3. Transfer the latest verified backup archive to `/tmp/restore_backup.tar.gz`.
4. Run restore:
   ```bash
   cd /opt/harbour/backend
   python scripts/restore.py /tmp/restore_backup.tar.gz \
       --db-target /opt/harbour/backend/harbour.db \
       --storage-target /opt/harbour/storage
   ```
5. Apply any pending migrations:
   ```bash
   alembic upgrade head
   ```
6. Start Harbour service:
   ```bash
   sudo systemctl start harbour
   ```
7. Verify readiness probe:
   ```bash
   curl http://127.0.0.1:8000/api/v1/ready
   ```

### Scenario B: Restoring into an Isolated Test Directory (Drill)
To perform regular disaster recovery drills without touching live services:

```bash
python scripts/restore.py /opt/harbour/backups/latest.tar.gz \
    --db-target /tmp/test_restore/harbour.db \
    --storage-target /tmp/test_restore/storage
```

---

## 5. Security & Off-Site Replication

1. **Permissions**: Ensure `/opt/harbour/backups` is owned by user `harbour` with permissions `chmod 700`.
2. **Off-site Sync**: Backups should be replicated to an encrypted off-site cloud storage bucket (e.g., AWS S3 with Glacier retention, GCP Cloud Storage) using tools like `rclone` or `aws s3 sync`.
3. **Encryption at Rest**: Ensure destination volumes or buckets have server-side encryption enabled (AES-256).
