"""Public QR complaint form: anyone with the printed code can report a problem."""
import pytest
from sqlalchemy import select

from app.core import rate_limit
from app.db.enums import RequestSource, RequestStatus
from app.db.models import FileMetadata, MaintenanceRequest, Notification, QRReference
from app.services import qr_codes
from tests.test_phase11 import (  # noqa: F401  (fixtures re-used)
    PNG_BYTES,
    bearer,
    phase11_context,
    session_factory,
)

JPEG = b"\xff\xd8\xff\xe0public-qr-photo"


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    rate_limit._limiter.reset()
    yield
    rate_limit._limiter.reset()


@pytest.fixture
def qr(phase11_context, monkeypatch):
    payloads: list[str] = []
    monkeypatch.setattr(qr_codes, "_qr_png", lambda p: payloads.append(p) or PNG_BYTES)
    context = phase11_context
    created = context["client"].post(
        f"/api/v1/organizations/{context['organization_id']}/qr-codes",
        headers=bearer(context["manager_id"]),
        json={"target_type": "ROOM", "target_id": context["room_id"]},
    )
    assert created.status_code == 201
    context["token"] = payloads[0].rsplit("/", 1)[1]
    context["qr_id"] = created.json()["id"]
    return context


def form(**overrides):
    data = {
        "reporter_name": "Priya Sharma",
        "reporter_contact": "+91 98765 43210",
        "title": "Washing machine leaking",
        "description": "Water pooling under machine 2.",
        "category": "PLUMBING",
    }
    data.update(overrides)
    return data


def test_public_form_describes_location_without_login(qr) -> None:
    response = qr["client"].get(f"/api/v1/public/qr/{qr['token']}")
    assert response.status_code == 200
    body = response.json()
    assert body["location_label"] == "North laundry room"
    assert "PLUMBING" in body["categories"]
    assert "organization_id" not in body and "target_id" not in body


def test_anonymous_report_reaches_manager_queue_and_notifies(qr, session_factory) -> None:
    client = qr["client"]
    response = client.post(f"/api/v1/public/qr/{qr['token']}/reports", data=form())
    assert response.status_code == 201, response.text
    assert response.json()["reference"].startswith("HR-")

    with session_factory() as database:
        request = database.scalar(select(MaintenanceRequest))
        assert request.source == RequestSource.PUBLIC_QR
        assert request.created_by is None
        assert request.reporter_name == "Priya Sharma"
        assert request.room_id == qr["room_id"]
        assert request.status == RequestStatus.OPEN
        assert database.scalar(
            select(Notification).where(Notification.recipient_user_id == qr["manager_id"])
        ) is not None

    org = qr["organization_id"]
    queue = client.get(f"/api/v1/organizations/{org}/maintenance-requests", headers=bearer(qr["manager_id"]))
    assert queue.status_code == 200
    item = queue.json()["items"][0]
    assert item["source"] == "PUBLIC_QR" and item["reporter_contact"] == "+91 98765 43210"
    detail = client.get(
        f"/api/v1/organizations/{org}/maintenance-requests/{item['id']}", headers=bearer(qr["manager_id"])
    )
    assert detail.status_code == 200
    assert "via QR" in detail.json()["status_history"][0]["actor_name"]
    # Residents never see other people's reports.
    mine = client.get(f"/api/v1/organizations/{org}/maintenance-requests", headers=bearer(qr["resident_id"]))
    assert mine.json()["total"] == 0


def test_report_with_photo_is_stored_privately(qr, session_factory) -> None:
    response = qr["client"].post(
        f"/api/v1/public/qr/{qr['token']}/reports",
        data=form(),
        files={"photo": ("leak.jpg", JPEG, "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    with session_factory() as database:
        photo = database.scalar(select(FileMetadata))
        assert photo.uploaded_by_user_id is None and photo.mime_type == "image/jpeg"
    pdf = qr["client"].post(
        f"/api/v1/public/qr/{qr['token']}/reports",
        data=form(),
        files={"photo": ("doc.pdf", b"%PDF-1.7 not a photo", "application/pdf")},
    )
    assert pdf.status_code == 415
    with session_factory() as database:
        assert database.query(MaintenanceRequest).count() == 1  # rejected report rolled back


@pytest.mark.parametrize(
    "overrides, field",
    [
        ({"reporter_name": ""}, "reporter_name"),
        ({"reporter_contact": "call me"}, "reporter_contact"),
        ({"title": "x"}, "title"),
        ({"description": "   "}, "description"),
        ({"category": "ROCKETS"}, "category"),
    ],
)
def test_invalid_reports_are_rejected(qr, overrides, field) -> None:
    response = qr["client"].post(f"/api/v1/public/qr/{qr['token']}/reports", data=form(**overrides))
    assert response.status_code == 422
    assert field in str(response.json())


def test_honeypot_unknown_and_revoked_codes_are_rejected(qr, session_factory) -> None:
    client = qr["client"]
    assert client.post(
        f"/api/v1/public/qr/{qr['token']}/reports", data=form(website="http://spam.example")
    ).status_code == 422
    assert client.get("/api/v1/public/qr/" + "A" * 43).status_code == 404
    assert client.get("/api/v1/public/qr/not-a-token").status_code == 404
    revoke = client.post(
        f"/api/v1/organizations/{qr['organization_id']}/qr-codes/{qr['qr_id']}/revoke",
        headers=bearer(qr["manager_id"]),
    )
    assert revoke.status_code == 200
    assert client.get(f"/api/v1/public/qr/{qr['token']}").status_code == 404
    assert client.post(f"/api/v1/public/qr/{qr['token']}/reports", data=form()).status_code == 404
    with session_factory() as database:
        assert database.query(MaintenanceRequest).count() == 0


def test_public_reports_are_rate_limited(qr) -> None:
    url = f"/api/v1/public/qr/{qr['token']}/reports"
    statuses = [qr["client"].post(url, data=form()).status_code for _ in range(6)]
    assert statuses[:5] == [201] * 5
    assert statuses[5] == 429
