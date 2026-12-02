"""Request-update emails go out only after a successful commit, in the background."""

import threading

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.session import build_engine
from app.services import email as email_service


class InlineThread:
    def __init__(self, target, **_kwargs):
        self.target = target

    def start(self):
        self.target()


@pytest.fixture
def session(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{tmp_path / 'emails.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(threading, "Thread", InlineThread)
    monkeypatch.setattr(settings, "resend_api_key", None)
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(settings, "email_from", "Harbour <me@example.com>")
    with sessionmaker(bind=engine)() as database:
        yield database
    engine.dispose()


def test_sent_only_after_commit_with_a_link(session, monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "_send_with", lambda provider, to, subject, text, html: sent.append((provider, to, subject, text)))
    email_service.queue_update_email(session, "resident@example.com", "Your request has been completed", "Tap fixed.", "/app/resident")
    assert sent == []
    session.commit()
    assert len(sent) == 1
    provider, to, subject, text = sent[0]
    assert (provider, to) == ("brevo", "resident@example.com")
    assert subject.endswith("Your request has been completed")
    assert "/app/resident" in text


def test_not_sent_when_the_change_is_rolled_back(session, monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "_send_with", lambda *args: sent.append(args))
    email_service.queue_update_email(session, "resident@example.com", "Heading", "Detail", "/app")
    session.rollback()
    session.commit()  # a later, unrelated commit must not send it either
    assert sent == []


def test_no_email_service_means_no_email(session, monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", None)
    sent = []
    monkeypatch.setattr(email_service, "_send_with", lambda *args: sent.append(args))
    email_service.queue_update_email(session, "resident@example.com", "Heading", "Detail", "/app")
    session.commit()
    assert sent == []


def test_a_failing_email_service_never_raises(session, monkeypatch):
    def boom(*args):
        raise email_service.EmailDeliveryError("Brevo is down")

    monkeypatch.setattr(email_service, "_send_with", boom)
    email_service.queue_update_email(session, "resident@example.com", "Heading", "Detail", "/app")
    session.commit()  # must not raise


def test_email_text_is_escaped():
    _subject, _text, html = email_service.render_update_email("<b>Hi</b>", "Tap \"fixed\" & done", "https://x/app")
    assert "<b>Hi</b>" not in html and "&lt;b&gt;Hi&lt;/b&gt;" in html
