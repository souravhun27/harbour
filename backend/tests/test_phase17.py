from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
import hashlib
from pathlib import Path
import sqlite3

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, settings, validate_production_configuration
from app.core.rate_limit import InMemoryRateLimiter, _limiter, get_client_ip
from app.core.security import JWT_ALGORITHM, hash_password, verify_password
from app.db.base import Base
from app.db.models import PasswordResetToken, User
from app.db.session import build_engine, get_db
from app.main import app

SECRET = "phase-seventeen-super-secure-test-secret-at-least-32-bytes"


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'phase17.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "jwt_secret_key", SECRET)
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "storage_dir", storage_dir)

    def override() -> Iterator[Session]:
        database = session_factory()
        try:
            yield database
        finally:
            database.close()

    _limiter.reset()
    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    _limiter.reset()


@pytest.fixture
def test_user(session_factory: sessionmaker[Session]) -> dict[str, str | int]:
    with session_factory() as db:
        pw = hash_password("ValidPassword123!")
        user = User(
            email="resident@example.com",
            password_hash=pw,
            full_name="Alex Resident",
            is_active=True,
            token_version=1,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return {"id": user.id, "email": user.email, "password": "ValidPassword123!"}


# ==============================================================================
# 1. Health, Readiness, and Security Headers / Request ID Middleware
# ==============================================================================

def test_health_check(client: TestClient):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "harbour-api"


def test_readiness_check_success(client: TestClient):
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["checks"]["database"] == "connected"
    assert data["checks"]["storage"] == "available"


def test_readiness_check_database_failure(client: TestClient):
    from unittest.mock import MagicMock

    mock_db = MagicMock()
    mock_db.execute.side_effect = Exception("Database connection failure simulated")

    def failing_db():
        yield mock_db

    app.dependency_overrides[get_db] = failing_db
    try:
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "unavailable"
        assert data["checks"]["database"] == "disconnected"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_security_headers_and_request_id(client: TestClient):
    # Without incoming X-Request-ID: middleware generates one
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert "X-Request-ID" in res.headers
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    # With client-provided X-Request-ID: middleware propagates it
    custom_id = "custom-trace-uuid-12345"
    res2 = client.get("/api/v1/health", headers={"X-Request-ID": custom_id})
    assert res2.headers["X-Request-ID"] == custom_id


# ==============================================================================
# 2. Password Recovery Workflow
# ==============================================================================

def test_forgot_password_generic_response_for_known_and_unknown_email(
    client: TestClient, test_user: dict[str, str | int], session_factory: sessionmaker[Session]
):
    # Known user
    res1 = client.post("/api/v1/auth/forgot-password", json={"email": "resident@example.com"})
    assert res1.status_code == 200
    data1 = res1.json()
    assert "instructions to reset your password" in data1["message"].lower()

    # Verify reset token was saved in database with hash
    with session_factory() as db:
        tokens = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == test_user["id"]).all()
        assert len(tokens) == 1
        assert tokens[0].token_hash is not None
        assert tokens[0].used_at is None
        assert tokens[0].expires_at > datetime.now(UTC)

    # Unknown user - identical response to prevent account enumeration
    res2 = client.post("/api/v1/auth/forgot-password", json={"email": "nonexistent@example.com"})
    assert res2.status_code == 200
    assert res2.json()["message"] == data1["message"]


def test_password_reset_flow_success(
    client: TestClient, test_user: dict[str, str | int], session_factory: sessionmaker[Session]
):
    raw_token = "secure-raw-token-abc-123-with-sufficient-length"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with session_factory() as db:
        reset_entry = PasswordResetToken(
            user_id=test_user["id"],
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
        db.add(reset_entry)
        db.commit()

    new_password = "BrandNewSecurePassword456!"
    res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "password": new_password},
    )
    assert res.status_code == 200
    assert "successfully reset" in res.json()["message"].lower()

    # Verify token marked used, user password updated, token_version incremented
    with session_factory() as db:
        token_in_db = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()
        assert token_in_db is not None
        assert token_in_db.used_at is not None

        user_in_db = db.query(User).filter(User.id == test_user["id"]).first()
        assert verify_password(user_in_db.password_hash, new_password)
        assert user_in_db.token_version == 2


def test_password_reset_rejects_used_token(
    client: TestClient, test_user: dict[str, str | int], session_factory: sessionmaker[Session]
):
    raw_token = "token-already-used-with-sufficient-length"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with session_factory() as db:
        db.add(PasswordResetToken(
            user_id=test_user["id"],
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
            used_at=datetime.now(UTC) - timedelta(minutes=5),
        ))
        db.commit()

    res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "password": "AnotherNewPassword789!"},
    )
    assert res.status_code == 400
    assert "invalid or expired" in res.json()["detail"].lower()


def test_password_reset_rejects_expired_token(
    client: TestClient, test_user: dict[str, str | int], session_factory: sessionmaker[Session]
):
    raw_token = "token-expired-with-sufficient-length"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with session_factory() as db:
        db.add(PasswordResetToken(
            user_id=test_user["id"],
            token_hash=token_hash,
            expires_at=datetime.now(UTC) - timedelta(minutes=1),  # Expired
        ))
        db.commit()

    res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "password": "AnotherNewPassword789!"},
    )
    assert res.status_code == 400
    assert "invalid or expired" in res.json()["detail"].lower()


def test_password_reset_rejects_invalid_token(client: TestClient):
    res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "totally-fake-token-with-length", "password": "ValidPassword999!"},
    )
    assert res.status_code == 400
    assert "invalid or expired" in res.json()["detail"].lower()


def test_password_reset_validates_password_length(client: TestClient):
    res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "some-token-with-length-20-chars", "password": "short"},  # < 12 chars
    )
    assert res.status_code == 422


def test_forgot_password_sends_real_email_via_resend_mock(
    client: TestClient,
    test_user: dict[str, str | int],
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
):
    from unittest.mock import MagicMock
    import httpx

    _limiter.reset()
    monkeypatch.setattr(settings, "resend_api_key", "re_mock_test_key_123456789")
    monkeypatch.setattr(settings, "frontend_url", "https://app.harbour.example")
    monkeypatch.setattr(settings, "email_from", "Harbour Security <security@harbour.example>")

    captured_requests = []

    def mock_post(url, *args, **kwargs):
        captured_requests.append({"url": str(url), "headers": kwargs.get("headers"), "json": kwargs.get("json")})
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 200
        mock_response.text = '{"id": "msg_mock_uuid_12345"}'
        mock_response.json.return_value = {"id": "msg_mock_uuid_12345"}
        return mock_response

    monkeypatch.setattr(httpx, "post", mock_post)

    res = client.post("/api/v1/auth/forgot-password", json={"email": test_user["email"]})
    assert res.status_code == 200
    assert "instructions to reset your password" in res.json()["message"].lower()

    # Verify Resend API was called with secure single-use token embedded in reset link
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req["url"] == "https://api.resend.com/emails"
    assert req["headers"]["Authorization"] == "Bearer re_mock_test_key_123456789"
    assert req["json"]["to"] == [test_user["email"]]
    assert req["json"]["from"] == "Harbour Security <security@harbour.example>"
    assert "Reset Your Password" in req["json"]["subject"]
    assert "https://app.harbour.example/reset-password?token=" in req["json"]["html"]
    assert "https://app.harbour.example/reset-password?token=" in req["json"]["text"]

    # Verify reset token in DB
    with session_factory() as db:
        tokens = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == test_user["id"]).all()
        assert len(tokens) == 1
        assert tokens[0].used_at is None


def test_forgot_password_email_provider_failure_returns_503_and_rolls_back(
    client: TestClient,
    test_user: dict[str, str | int],
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
):
    from unittest.mock import MagicMock
    import httpx

    _limiter.reset()
    monkeypatch.setattr(settings, "resend_api_key", "re_mock_test_key_123456789")

    def mock_post_fail(url, *args, **kwargs):
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 500
        mock_response.text = '{"message": "Internal Resend Server Error", "statusCode": 500}'
        mock_response.json.return_value = {"message": "Internal Resend Server Error", "statusCode": 500}
        return mock_response

    monkeypatch.setattr(httpx, "post", mock_post_fail)

    res = client.post("/api/v1/auth/forgot-password", json={"email": test_user["email"]})
    assert res.status_code == 503
    assert "unable to send password reset email" in res.json()["detail"].lower()

    # Verify that database rolled back: NO reset token exists for the user
    with session_factory() as db:
        tokens = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == test_user["id"]).all()
        assert len(tokens) == 0


def test_forgot_password_supersedes_previous_unexpired_tokens(
    client: TestClient,
    test_user: dict[str, str | int],
    session_factory: sessionmaker[Session],
):
    import app.services.auth as auth_service

    _limiter.reset()
    # Request 1
    res1 = client.post("/api/v1/auth/forgot-password", json={"email": test_user["email"]})
    assert res1.status_code == 200
    token1 = auth_service._LAST_GENERATED_RESET_TOKEN_FOR_TESTS
    assert token1 is not None

    # Request 2
    res2 = client.post("/api/v1/auth/forgot-password", json={"email": test_user["email"]})
    assert res2.status_code == 200
    token2 = auth_service._LAST_GENERATED_RESET_TOKEN_FOR_TESTS
    assert token2 is not None
    assert token1 != token2

    # Attempting to use token1 fails because it was superseded/deleted
    fail_res = client.post("/api/v1/auth/reset-password", json={"token": token1, "password": "NewValidPassword123!"})
    assert fail_res.status_code == 400
    assert "invalid or expired" in fail_res.json()["detail"].lower()

    # Using token2 succeeds
    success_res = client.post("/api/v1/auth/reset-password", json={"token": token2, "password": "NewValidPassword123!"})
    assert success_res.status_code == 200


def test_password_reset_preserves_tenant_isolation_and_roles(
    client: TestClient,
    session_factory: sessionmaker[Session],
):
    from app.db.enums import MembershipStatus, OrganizationType
    from app.db.models import Organization, OrganizationMembership
    import app.services.auth as auth_service

    _limiter.reset()
    # Create an organization and standard resident user
    with session_factory() as db:
        org = Organization(name="Isolated Org", slug="isolated-org", organization_type=OrganizationType.RESIDENTIAL)
        user = User(
            email="tenant_resident@example.com",
            password_hash=hash_password("InitialPassword123!"),
            full_name="Tenant Resident",
            is_active=True,
            is_platform_admin=False,
            token_version=1,
        )
        db.add_all([org, user])
        db.flush()
        membership = OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            role="RESIDENT",
            status=MembershipStatus.ACTIVE,
        )
        db.add(membership)
        db.commit()
        org_id = org.id

    # Request reset & complete reset
    res = client.post("/api/v1/auth/forgot-password", json={"email": "tenant_resident@example.com"})
    assert res.status_code == 200
    token = auth_service._LAST_GENERATED_RESET_TOKEN_FOR_TESTS

    reset_res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "UpdatedPassword456!"})
    assert reset_res.status_code == 200

    # Log in with new credentials
    login_res = client.post("/api/v1/auth/login", json={"email": "tenant_resident@example.com", "password": "UpdatedPassword456!"})
    assert login_res.status_code == 200
    access_token = login_res.json()["access_token"]

    # Verify user profile retains same role, membership, and is_platform_admin=False
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert me_res.status_code == 200
    profile = me_res.json()
    assert profile["is_platform_admin"] is False
    assert len(profile["memberships"]) == 1
    assert profile["memberships"][0]["organization_id"] == org_id
    assert profile["memberships"][0]["role"] == "RESIDENT"


# ==============================================================================
# 3. Session Revocation (token_version) & Logout
# ==============================================================================

def test_session_invalidation_on_logout(client: TestClient, test_user: dict[str, str | int]):
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": test_user["email"], "password": test_user["password"]},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # Protected endpoint accessible
    me_res = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == test_user["email"]

    # Logout
    logout_res = client.post("/api/v1/auth/logout", headers=auth_headers)
    assert logout_res.status_code == 204

    # Now rejected because token_version was incremented
    me_after_logout = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me_after_logout.status_code == 401
    assert "invalid or missing authentication credentials" in me_after_logout.json()["detail"].lower()


def test_password_change_revokes_previous_sessions(
    client: TestClient, test_user: dict[str, str | int], session_factory: sessionmaker[Session]
):
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": test_user["email"], "password": test_user["password"]},
    )
    assert login_res.status_code == 200
    old_token = login_res.json()["access_token"]
    old_headers = {"Authorization": f"Bearer {old_token}"}

    # Reset password
    raw_token = "password-reset-token-xyz-long-enough"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with session_factory() as db:
        db.add(PasswordResetToken(
            user_id=test_user["id"],
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        ))
        db.commit()

    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "password": "BrandNewPassword123!"},
    )
    assert reset_res.status_code == 200

    # Old token is now invalid
    me_res = client.get("/api/v1/auth/me", headers=old_headers)
    assert me_res.status_code == 401


# ==============================================================================
# 4. Rate Limiting Unit & Integration Tests
# ==============================================================================

def test_rate_limiter_in_memory():
    limiter = InMemoryRateLimiter()
    client_key = "test-ip:192.168.1.100"

    allowed1, _ = limiter.check(client_key, max_requests=2, window_seconds=60)
    assert allowed1 is True
    allowed2, _ = limiter.check(client_key, max_requests=2, window_seconds=60)
    assert allowed2 is True
    allowed3, retry_after = limiter.check(client_key, max_requests=2, window_seconds=60)
    assert allowed3 is False
    assert retry_after > 0

    # Different key is permitted
    allowed_other, _ = limiter.check("test-ip:192.168.1.101", max_requests=2, window_seconds=60)
    assert allowed_other is True


def test_rate_limiter_endpoint_429(client: TestClient):
    _limiter.reset()

    # The forgot-password endpoint allows 5 requests per 900 seconds.
    # 5 requests succeed, 6th returns 429
    for i in range(5):
        res = client.post("/api/v1/auth/forgot-password", json={"email": f"test{i}@example.com"})
        assert res.status_code == 200

    res_blocked = client.post("/api/v1/auth/forgot-password", json={"email": "test-extra@example.com"})
    assert res_blocked.status_code == 429
    assert "Retry-After" in res_blocked.headers
    assert "too many requests" in res_blocked.json()["detail"].lower()


def test_rate_limiter_trusted_proxy_extraction(monkeypatch: pytest.MonkeyPatch):
    from starlette.requests import Request

    monkeypatch.setattr(settings, "trusted_proxies", "")

    # Case 1: Untrusted direct client IP tries spoofing X-Forwarded-For
    scope = {
        "type": "http",
        "client": ("203.0.113.195", 12345),
        "headers": [(b"x-forwarded-for", b"198.51.100.1")],
    }
    req = Request(scope)
    extracted_ip = get_client_ip(req)
    assert extracted_ip == "203.0.113.195"

    # Case 2: Configured trusted proxy (127.0.0.1) forwards real client
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1")
    scope_trusted = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"198.51.100.1, 10.0.0.1")],
    }
    req_trusted = Request(scope_trusted)
    extracted_trusted = get_client_ip(req_trusted)
    assert extracted_trusted == "198.51.100.1"


# ==============================================================================
# 5. Production Configuration Safety Checks
# ==============================================================================

def test_production_configuration_validation():
    # In development mode, standard test settings pass
    dev_settings = Settings(
        environment="development",
        jwt_secret_key="insecure-dev-secret",
        frontend_origins="*",
    )
    validate_production_configuration(dev_settings)

    # In production mode with weak secret -> raises RuntimeError
    prod_bad_secret = Settings(
        environment="production",
        jwt_secret_key="insecure-secret-key-too-short",
        frontend_origins="https://harbour.example.com",
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY must be provided and contain at least 32 bytes"):
        validate_production_configuration(prod_bad_secret)

    # In production mode with wildcard CORS -> raises RuntimeError
    prod_wildcard_cors = Settings(
        environment="production",
        jwt_secret_key="a-very-long-production-secret-key-with-sufficient-entropy-12345",
        frontend_origins="*",
    )
    with pytest.raises(RuntimeError, match="Wildcard '\\*' CORS origin is not permitted in production"):
        validate_production_configuration(prod_wildcard_cors)

    # In production mode with valid secure configuration -> succeeds
    prod_valid = Settings(
        environment="production",
        jwt_secret_key="a-very-long-production-secret-key-with-sufficient-entropy-12345",
        frontend_origins="https://harbour.example.com",
    )
    validate_production_configuration(prod_valid)


# ==============================================================================
# 6. Backup & Restore Scripts Execution
# ==============================================================================

def test_backup_and_restore_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from scripts.backup import create_backup
    from scripts.restore import restore_backup

    # 1. Create a dummy test SQLite DB and a file in storage
    db_file = tmp_path / "test_harbour.db"
    conn = sqlite3.connect(str(db_file))
    cur = conn.cursor()
    cur.execute("CREATE TABLE test_table (id INTEGER PRIMARY KEY, note TEXT);")
    cur.execute("INSERT INTO test_table (note) VALUES ('Phase 17 backup test record');")
    conn.commit()
    conn.close()

    storage_dir = tmp_path / "test_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    (storage_dir / "sample.txt").write_text("Storage content test", encoding="utf-8")

    backups_dir = tmp_path / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    # Configure settings for backup script
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_file}")
    monkeypatch.setattr(settings, "storage_dir", storage_dir)

    # 2. Run backup
    archive_path, checksum_path = create_backup(
        destination_dir=backups_dir,
        retention_count=7,
    )
    assert archive_path.exists()
    assert checksum_path.exists()

    # 3. Verify backup archive with restore script in verify-only mode
    isolated_db = tmp_path / "isolated_db" / "restored.db"
    isolated_storage = tmp_path / "isolated_storage"
    manifest_info = restore_backup(
        archive_path=archive_path,
        target_db_path=isolated_db,
        target_storage_dir=isolated_storage,
        verify_only=True,
    )
    assert manifest_info["manifest"]["version"] == "1.0"
    assert manifest_info["status"] == "verified"

    # 4. Perform actual extraction
    restore_backup(
        archive_path=archive_path,
        target_db_path=isolated_db,
        target_storage_dir=isolated_storage,
        verify_only=False,
    )

    # 5. Verify restored database and storage files
    assert isolated_db.exists()
    restored_conn = sqlite3.connect(str(isolated_db))
    restored_cur = restored_conn.cursor()
    restored_cur.execute("SELECT note FROM test_table WHERE id = 1;")
    row = restored_cur.fetchone()
    restored_conn.close()

    assert row is not None
    assert row[0] == "Phase 17 backup test record"

    restored_file = isolated_storage / "sample.txt"
    assert restored_file.exists()
    assert restored_file.read_text(encoding="utf-8") == "Storage content test"
