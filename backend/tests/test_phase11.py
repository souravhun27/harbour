from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from threading import Barrier

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import JWT_ALGORITHM, hash_password
from app.db.base import Base
from app.db.enums import (
    MembershipRole,
    MembershipStatus,
    OrganizationType,
    QRTargetType,
    RoomType,
)
from app.db.models import FileMetadata, Organization, OrganizationMembership, QRReference, Room, User
from app.db.session import build_engine, get_db
from app.main import app
from app.services import maintenance_attachments, qr_codes
from app.services.private_storage import StorageError, storage_path, write_private_file


TEST_SECRET = "phase-eleven-api-tests-use-a-secret-with-32-bytes"
PNG_BYTES = b"\x89PNG\r\n\x1a\nphase-eleven-test-image"


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase11-tests.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def phase11_context(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret_key", TEST_SECRET)
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "private-storage")
    monkeypatch.setattr(settings, "max_upload_file_bytes", 1024)
    monkeypatch.setattr(settings, "max_attachments_per_request", 2)

    def override_get_db() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    app.dependency_overrides[get_db] = override_get_db
    with session_factory() as database:
        organization = Organization(
            name="Phase Eleven Homes",
            slug="phase-eleven-homes",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        other_organization = Organization(
            name="Other Homes",
            slug="other-homes",
            organization_type=OrganizationType.RESIDENTIAL,
        )
        database.add_all([organization, other_organization])
        database.flush()
        manager = User(
            email="manager-phase11@example.test",
            full_name="Phase Eleven Manager",
            password_hash=hash_password("manager-password"),
            is_active=True,
        )
        resident = User(
            email="resident-phase11@example.test",
            full_name="Phase Eleven Resident",
            password_hash=hash_password("resident-password"),
            is_active=True,
        )
        outsider = User(
            email="outsider-phase11@example.test",
            full_name="Outside Resident",
            password_hash=hash_password("outsider-password"),
            is_active=True,
        )
        database.add_all([manager, resident, outsider])
        database.flush()
        database.add_all(
            [
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=manager.id,
                    role=MembershipRole.MANAGER,
                    status=MembershipStatus.ACTIVE,
                ),
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=resident.id,
                    role=MembershipRole.RESIDENT,
                    status=MembershipStatus.ACTIVE,
                ),
                OrganizationMembership(
                    organization_id=other_organization.id,
                    user_id=outsider.id,
                    role=MembershipRole.RESIDENT,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        room = Room(
            organization_id=organization.id,
            name="North laundry room",
            room_type=RoomType.LAUNDRY,
        )
        database.add(room)
        database.commit()
        context = {
            "organization_id": organization.id,
            "other_organization_id": other_organization.id,
            "manager_id": manager.id,
            "resident_id": resident.id,
            "outsider_id": outsider.id,
            "room_id": room.id,
            "session_factory": session_factory,
            "storage_dir": settings.storage_dir,
        }

    with TestClient(app) as client:
        context["client"] = client
        yield context
    app.dependency_overrides.clear()


def bearer(user_id: int) -> dict[str, str]:
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def test_private_storage_rejects_traversal_and_preserves_collisions(
    tmp_path, monkeypatch
) -> None:
    root = tmp_path / "private-storage"
    monkeypatch.setattr(settings, "storage_dir", root)
    existing = root / "attachments" / "1" / "same.bin"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"original")

    with pytest.raises(StorageError):
        storage_path("../outside.bin")
    with pytest.raises(StorageError):
        write_private_file("attachments/1/same.bin", b"replacement")

    assert existing.read_bytes() == b"original"


def make_request(context, *, user_key: str = "resident_id") -> int:
    response = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}/maintenance-requests",
        headers=bearer(context[user_key]),
        json={
            "title": "Laundry leak",
            "description": "Water is leaking beneath the machine.",
            "category": "PLUMBING",
            "room_id": context["room_id"],
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_attachment_upload_download_and_duplicate_rejection(phase11_context) -> None:
    context = phase11_context
    request_id = make_request(context)
    path = (
        f"/api/v1/organizations/{context['organization_id']}"
        f"/maintenance-requests/{request_id}/attachments"
    )
    first = context["client"].post(
        path,
        headers=bearer(context["manager_id"]),
        files={"file": ("../proof.png", PNG_BYTES, "image/png")},
    )
    assert first.status_code == 201
    attachment = first.json()
    assert attachment["original_filename"] == "proof.png"
    assert attachment["mime_type"] == "image/png"
    assert attachment["content_url"].endswith(f"/files/{attachment['id']}/content")

    duplicate = context["client"].post(
        path,
        headers=bearer(context["resident_id"]),
        files={"file": ("duplicate.png", PNG_BYTES, "image/png")},
    )
    assert duplicate.status_code == 409

    downloaded = context["client"].get(
        attachment["content_url"],
        headers=bearer(context["resident_id"]),
        params={"inline": "true"},
    )
    assert downloaded.status_code == 200
    assert downloaded.content == PNG_BYTES
    assert downloaded.headers["content-type"] == "image/png"
    assert downloaded.headers["content-disposition"].startswith("inline;")
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert downloaded.headers["x-content-type-options"] == "nosniff"

    listed = context["client"].get(path, headers=bearer(context["resident_id"]))
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["max_per_request"] == 2
    assert listed.json()["max_file_bytes"] == 1024


@pytest.mark.parametrize(
    ("filename", "content", "expected_status"),
    [
        ("fake.png", b"%PDF-1.7 not a png", 415),
        ("unsupported.txt", b"plain text", 415),
        ("empty.pdf", b"", 415),
        ("large.pdf", b"%PDF-" + b"x" * 2048, 413),
    ],
)
def test_attachment_rejects_mismatched_empty_unsupported_and_large_files(
    phase11_context, filename, content, expected_status
) -> None:
    context = phase11_context
    request_id = make_request(context)
    response = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}"
        f"/maintenance-requests/{request_id}/attachments",
        headers=bearer(context["resident_id"]),
        files={"file": (filename, content, "application/octet-stream")},
    )
    assert response.status_code == expected_status


def test_attachment_access_is_tenant_scoped_and_pdf_is_download_only(
    phase11_context,
) -> None:
    context = phase11_context
    request_id = make_request(context)
    uploaded = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}"
        f"/maintenance-requests/{request_id}/attachments",
        headers=bearer(context["resident_id"]),
        files={"file": ("invoice.pdf", b"%PDF-1.7 body", "application/pdf")},
    )
    assert uploaded.status_code == 201
    content_url = uploaded.json()["content_url"]
    assert context["client"].get(
        content_url, headers=bearer(context["outsider_id"])
    ).status_code == 404
    pdf = context["client"].get(
        content_url, headers=bearer(context["resident_id"]), params={"inline": "true"}
    )
    assert pdf.status_code == 200
    assert pdf.headers["content-disposition"].startswith("attachment;")


def test_qr_code_generation_resolution_and_revocation(phase11_context, monkeypatch) -> None:
    context = phase11_context
    payloads: list[str] = []
    monkeypatch.setattr(
        qr_codes,
        "_qr_png",
        lambda payload: payloads.append(payload) or PNG_BYTES,
    )
    base = f"/api/v1/organizations/{context['organization_id']}/qr-codes"
    generated = context["client"].post(
        base,
        headers=bearer(context["manager_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    assert generated.status_code == 201
    record = generated.json()
    assert "token" not in record
    assert payloads and payloads[0].startswith("http://127.0.0.1:5173/qr/")
    token = payloads[0].rsplit("/", 1)[1]

    duplicate = context["client"].post(
        base,
        headers=bearer(context["manager_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    assert duplicate.status_code == 409

    denied = context["client"].post(
        base,
        headers=bearer(context["resident_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    assert denied.status_code == 404

    image = context["client"].get(
        f"{base}/{record['id']}/image",
        headers=bearer(context["manager_id"]),
    )
    assert image.status_code == 200
    assert image.content == PNG_BYTES
    assert image.headers["content-type"] == "image/png"
    assert image.headers["cache-control"] == "private, no-store"

    resolved = context["client"].get(
        f"/api/v1/qr-codes/resolve/{token}",
        headers=bearer(context["resident_id"]),
    )
    assert resolved.status_code == 200
    assert resolved.json()["label"] == "North laundry room"

    malformed = context["client"].get(
        "/api/v1/qr-codes/resolve/☃",
        headers=bearer(context["resident_id"]),
    )
    assert malformed.status_code == 404

    revoked = context["client"].post(
        f"{base}/{record['id']}/revoke",
        headers=bearer(context["manager_id"]),
    )
    assert revoked.status_code == 200
    assert revoked.json()["is_active"] is False
    assert context["client"].get(
        f"/api/v1/qr-codes/resolve/{token}",
        headers=bearer(context["resident_id"]),
    ).status_code == 404


def test_qr_png_generation_returns_png_bytes() -> None:
    assert qr_codes._qr_png("https://harbour.example/qr/example").startswith(
        b"\x89PNG\r\n\x1a\n"
    )


def test_qr_resolution_requires_active_organization_membership(phase11_context, monkeypatch) -> None:
    context = phase11_context
    payloads: list[str] = []
    monkeypatch.setattr(
        qr_codes,
        "_qr_png",
        lambda payload: payloads.append(payload) or PNG_BYTES,
    )
    response = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}/qr-codes",
        headers=bearer(context["manager_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    token = payloads[0].rsplit("/", 1)[1]
    assert response.status_code == 201
    assert context["client"].get(
        f"/api/v1/qr-codes/resolve/{token}",
        headers=bearer(context["outsider_id"]),
    ).status_code == 404


def test_concurrent_qr_generation_creates_only_one_active_code(
    phase11_context, monkeypatch
) -> None:
    context = phase11_context
    monkeypatch.setattr(qr_codes, "_qr_png", lambda _payload: PNG_BYTES)
    barrier = Barrier(2)

    def create() -> str:
        with context["session_factory"]() as database:
            user = database.get(User, context["manager_id"])
            assert user is not None
            barrier.wait(timeout=10)
            try:
                qr_codes.create_qr_code(
                    database,
                    context["organization_id"],
                    user,
                    QRTargetType.ROOM,
                    context["room_id"],
                )
            except qr_codes.QRConflict:
                return "conflict"
            return "created"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: create(), range(2)))

    assert results.count("created") == 1
    assert results.count("conflict") == 1
    with context["session_factory"]() as database:
        active_codes = (
            database.query(QRReference)
            .filter(QRReference.is_active.is_(True))
            .count()
        )
        assert active_codes == 1


def test_attachment_count_limit_applies_to_request(phase11_context) -> None:
    context = phase11_context
    request_id = make_request(context)
    path = (
        f"/api/v1/organizations/{context['organization_id']}"
        f"/maintenance-requests/{request_id}/attachments"
    )
    for name, payload in [("one.pdf", b"%PDF-1.1 one"), ("two.pdf", b"%PDF-1.1 two")]:
        response = context["client"].post(
            path,
            headers=bearer(context["resident_id"]),
            files={"file": (name, payload, "application/pdf")},
        )
        assert response.status_code == 201
    limited = context["client"].post(
        path,
        headers=bearer(context["resident_id"]),
        files={"file": ("three.pdf", b"%PDF-1.1 three", "application/pdf")},
    )
    assert limited.status_code == 409


def test_concurrent_uploads_cannot_exceed_request_limit(phase11_context) -> None:
    context = phase11_context
    request_id = make_request(context)
    barrier = Barrier(3)

    def upload(index: int) -> str:
        with context["session_factory"]() as database:
            user = database.get(User, context["resident_id"])
            assert user is not None
            barrier.wait(timeout=10)
            try:
                maintenance_attachments.upload_attachment(
                    database,
                    context["organization_id"],
                    request_id,
                    user,
                    filename=f"evidence-{index}.pdf",
                    source=BytesIO(f"%PDF-1.7 evidence {index}".encode()),
                )
            except maintenance_attachments.AttachmentConflict:
                return "conflict"
            return "uploaded"

    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(upload, range(3)))

    assert results.count("uploaded") == 2
    assert results.count("conflict") == 1
    with context["session_factory"]() as database:
        assert database.query(FileMetadata).count() == 2


def test_failed_attachment_commit_removes_file_and_metadata(
    phase11_context, monkeypatch
) -> None:
    context = phase11_context
    request_id = make_request(context)

    def fail_commit(_database):
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    failed = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}"
        f"/maintenance-requests/{request_id}/attachments",
        headers=bearer(context["resident_id"]),
        files={"file": ("evidence.png", PNG_BYTES, "image/png")},
    )
    assert failed.status_code == 500
    assert not list(context["storage_dir"].rglob("*.bin"))
    with context["session_factory"]() as database:
        assert database.query(FileMetadata).count() == 0


def test_failed_qr_commit_removes_image_and_reference(
    phase11_context, monkeypatch
) -> None:
    context = phase11_context
    monkeypatch.setattr(qr_codes, "_qr_png", lambda _payload: PNG_BYTES)

    def fail_commit(_database):
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    failed = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}/qr-codes",
        headers=bearer(context["manager_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    assert failed.status_code == 500
    assert not list(context["storage_dir"].rglob("*.png"))
    with context["session_factory"]() as database:
        assert database.query(QRReference).count() == 0
