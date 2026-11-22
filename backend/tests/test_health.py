import asyncio

from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import app, unexpected_error_handler


def test_application_imports_and_health_is_public() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "harbour-api"}


def test_health_response_does_not_disclose_secrets(
    monkeypatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "do-not-disclose-this-value")
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert "do-not-disclose-this-value" not in response.text
    assert set(response.json()) == {"status", "service"}


def test_unknown_api_path_returns_not_found() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/not-a-real-endpoint")

    assert response.status_code == 404


def test_cors_allows_configured_frontend_and_rejects_other_origins() -> None:
    with TestClient(app) as client:
        allowed = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        rejected = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in rejected.headers


def test_cors_allows_auth_post_and_authorization_header() -> None:
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_cors_allows_organization_patch() -> None:
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/organizations/1/settings",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]


def test_unexpected_error_response_hides_internal_details() -> None:
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/example",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "root_path": "",
        }
    )
    private_detail = "database password must not be returned"
    response = asyncio.run(
        unexpected_error_handler(request, RuntimeError(private_detail))
    )

    assert response.status_code == 500
    assert private_detail.encode() not in response.body
    assert response.body == b'{"detail":"Internal server error"}'
