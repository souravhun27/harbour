from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_title: str = "Harbour API"
    app_version: str = "0.1.0"
    environment: str = Field(default="development")
    frontend_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173"
    )
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'harbour.db').as_posix()}"
    jwt_secret_key: str | None = None
    access_token_expire_minutes: int = Field(default=480, ge=1, le=1440)  # 8 hours: a full working day or demo
    password_reset_expire_minutes: int = Field(default=30, ge=5, le=1440)
    admin_email: str | None = None
    admin_password: str | None = None
    storage_dir: Path = BACKEND_ROOT.parent / "storage"
    max_upload_file_bytes: int = Field(default=10 * 1024 * 1024, ge=1, le=100 * 1024 * 1024)
    max_attachments_per_request: int = Field(default=10, ge=1, le=100)
    public_app_base_url: str = "http://127.0.0.1:5173"
    invitation_expire_days: int = Field(default=7, ge=1, le=60)
    trusted_proxies: str = ""
    rate_limit_enabled: bool = False
    # Harbour HQ must sign in at /hq with an authenticator code (two-step).
    hq_two_factor_required: bool = True
    hq_totp_issuer: str = "Harbour HQ"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True
    resend_api_key: str | None = None
    # Brevo sends over HTTPS, so it works on hosts that block SMTP (e.g. Render free).
    brevo_api_key: str | None = None
    email_from: str | None = None
    # Harbour Assistant AI (all optional; without a key it answers from its
    # built-in guide). Free tiers: GEMINI_API_KEY (Google AI Studio) or
    # GROQ_API_KEY (console.groq.com). ANTHROPIC_API_KEY is a paid option.
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    anthropic_api_key: str | None = None
    assistant_provider: str | None = None  # "gemini", "groq" or "claude"; default: first key set
    assistant_model: str | None = None  # default: the provider's recommended model
    frontend_url: str | None = None
    # Keep a copy of uploaded files in the database so they survive disk wipes
    # on free hosts. Default: on with PostgreSQL, off with SQLite.
    store_files_in_database: bool | None = None
    # When set (e.g. /app/frontend/dist in Docker), the API also serves the
    # built website so both live on one address.
    frontend_dist_dir: Path | None = None

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def trusted_proxy_hosts(self) -> list[str]:
        return [
            proxy.strip()
            for proxy in self.trusted_proxies.split(",")
            if proxy.strip()
        ]

    @property
    def effective_frontend_url(self) -> str:
        return (self.frontend_url or self.public_app_base_url).strip().rstrip("/")

    @property
    def effective_email_from(self) -> str:
        return (self.email_from or self.smtp_from_email or f"{self.app_title} <noreply@resend.dev>").strip()

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Accept the URLs free Postgres hosts hand out (Neon, Supabase, Render).

        They use ``postgres://`` or ``postgresql://``; SQLAlchemy needs an
        explicit, installed driver, so both become ``postgresql+psycopg2://``.
        """
        url = value.strip()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg2://" + url[len(prefix):]
        return url

    @property
    def uses_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @field_validator("public_app_base_url")
    @classmethod
    def validate_public_app_base_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("PUBLIC_APP_BASE_URL must be an absolute HTTP(S) URL without credentials, query, or fragment")
        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("PUBLIC_APP_BASE_URL contains an invalid port") from exc
        return normalized

    @field_validator("frontend_url")
    @classmethod
    def validate_frontend_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("FRONTEND_URL must be an absolute HTTP(S) URL without credentials, query, or fragment")
        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("FRONTEND_URL contains an invalid port") from exc
        return normalized

    @field_validator("storage_dir")
    @classmethod
    def resolve_storage_dir(cls, value: Path) -> Path:
        expanded = value.expanduser()
        if not expanded.is_absolute():
            expanded = BACKEND_ROOT / expanded
        return expanded.resolve()

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.frontend_origins.split(",")
            if origin.strip()
        ]


def validate_production_configuration(app_settings: Settings) -> None:
    if not app_settings.is_production:
        return
    errors: list[str] = []
    secret = app_settings.jwt_secret_key
    if not secret or len(secret.encode("utf-8")) < 32:
        errors.append("JWT_SECRET_KEY must be provided and contain at least 32 bytes in production")
    elif secret.lower() in {
        "secret",
        "change-me",
        "your-secret-key",
        "phase-sixteen-tests-use-a-secret-with-at-least-32-bytes",
    }:
        errors.append("JWT_SECRET_KEY must not use a test or example placeholder in production")

    for origin in app_settings.cors_origins:
        if origin == "*":
            errors.append("Wildcard '*' CORS origin is not permitted in production")
        elif "localhost" in origin or "127.0.0.1" in origin:
            errors.append(f"Localhost CORS origin '{origin}' is not permitted in production")

    if app_settings.admin_email and not app_settings.admin_password:
        errors.append("ADMIN_PASSWORD must be configured when ADMIN_EMAIL is set in production")

    if errors:
        raise RuntimeError("Production configuration validation failed:\n - " + "\n - ".join(errors))


settings = Settings()
validate_production_configuration(settings)
