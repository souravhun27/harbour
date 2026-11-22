"""Brevo email option: HTTPS API, used on hosts that block SMTP ports."""
import httpx

from app.core.config import settings
from app.services import email as email_service


def test_brevo_is_picked_and_sends_over_https(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", None)
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(settings, "email_from", "Harbour <me@example.com>")
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return httpx.Response(201, json={"messageId": "abc"})

    monkeypatch.setattr(email_service.httpx, "post", fake_post)
    assert email_service.email_provider() == "brevo"
    status = email_service.deliver_invitation_email("guest@example.com", "Green Valley", "MANAGER", "https://x/invite/t")
    assert status == "SENT"
    assert sent["url"] == "https://api.brevo.com/v3/smtp/email"
    assert sent["headers"]["api-key"] == "xkeysib-test"
    assert sent["json"]["sender"] == {"name": "Harbour", "email": "me@example.com"}
    assert sent["json"]["to"] == [{"email": "guest@example.com"}]


def test_brevo_rejection_reports_failed(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", None)
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "brevo_api_key", "bad")
    monkeypatch.setattr(settings, "email_from", "me@example.com")
    monkeypatch.setattr(email_service.httpx, "post", lambda *a, **k: httpx.Response(401, text="unauthorized"))
    assert email_service.deliver_invitation_email("g@example.com", "GV", "STAFF", "https://x/i/t") == "FAILED"
