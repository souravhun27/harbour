import logging
import uuid

from fastapi import Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.admin import router as admin_organizations_router
from app.api.v1.platform_console import router as platform_console_router
from app.api.v1.auth import router as auth_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.maintenance import router as maintenance_router
from app.api.v1.bookings import router as bookings_router
from app.api.v1.organization_information import (
    router as organization_information_router,
)
from app.api.v1.announcements import router as announcements_router
from app.api.v1.experience import router as experience_router
from app.api.v1.files import router as files_router
from app.api.v1.assistant import router as assistant_router
from app.api.v1.invitations import (
    organization_router as invitations_organization_router,
    public_router as invitations_public_router,
)
from app.api.v1.qr_codes import router as qr_codes_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.buildings import router as buildings_router
from app.api.v1.org_admin_center import router as org_admin_center_router
from app.api.v1.public_reports import router as public_reports_router
from app.api.v1.owner import router as owner_router
from app.api.v1.positions import catalog_router as position_catalog_router
from app.api.v1.positions import router as positions_router
from app.api.v1.scopes import router as scopes_router
from app.api.v1.teams import router as teams_router
from app.api.v1.joining import (
    me_router as joining_me_router,
    organization_router as joining_organization_router,
    public_router as joining_public_router,
)
from app.core.config import settings
from app.db.session import get_db


logger = logging.getLogger("harbour.api")

app = FastAPI(title=settings.app_title, version=settings.app_version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def security_and_tracing_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    safe_errors = [
        {
            "loc": error.get("loc", ()),
            "msg": error.get("msg", "Invalid request"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"detail": safe_errors},
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.error(
        "Unhandled request error [%s] for %s %s",
        request_id,
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
        headers={"X-Request-ID": request_id},
    )


@app.get("/api/v1/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "harbour-api"}


@app.get("/api/v1/ready")
async def ready(database: Session = Depends(get_db)) -> JSONResponse:
    checks = {"database": "disconnected", "storage": "unavailable"}
    try:
        database.execute(text("SELECT 1"))
        checks["database"] = "connected"
    except Exception:
        logger.exception("Readiness probe: database connectivity check failed")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "checks": checks},
        )

    try:
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        checks["storage"] = "available"
    except Exception:
        logger.exception("Readiness probe: storage directory access failed")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "checks": checks},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ready", "checks": checks},
    )


app.include_router(auth_router, prefix="/api/v1/auth", tags=["authentication"])
app.include_router(
    organizations_router,
    prefix="/api/v1/organizations",
    tags=["organizations"],
)
app.include_router(
    maintenance_router,
    prefix="/api/v1/organizations",
    tags=["maintenance requests"],
)
app.include_router(
    bookings_router,
    prefix="/api/v1/organizations",
    tags=["shared-space bookings"],
)
app.include_router(
    organization_information_router,
    prefix="/api/v1/organizations",
    tags=["organization information"],
)
app.include_router(
    announcements_router,
    prefix="/api/v1/organizations",
    tags=["announcements and notifications"],
)
app.include_router(
    files_router,
    prefix="/api/v1/organizations",
    tags=["maintenance attachments"],
)
app.include_router(
    qr_codes_router,
    prefix="/api/v1",
    tags=["QR codes"],
)
app.include_router(
    assistant_router,
    prefix="/api/v1/organizations",
    tags=["assistant"],
)
app.include_router(
    invitations_organization_router,
    prefix="/api/v1/organizations",
    tags=["invitations and members"],
)
app.include_router(
    invitations_public_router,
    prefix="/api/v1/invitations",
    tags=["invitations"],
)
app.include_router(admin_organizations_router)
app.include_router(platform_console_router)
app.include_router(
    experience_router,
    prefix="/api/v1/organizations",
    tags=["dashboards, conversations and information fields"],
)
app.include_router(analytics_router)
app.include_router(
    buildings_router,
    prefix="/api/v1/organizations",
    tags=["building hierarchy"],
)
app.include_router(
    org_admin_center_router,
    prefix="/api/v1/organizations",
    tags=["organization admin center"],
)
app.include_router(public_reports_router)
app.include_router(position_catalog_router)
app.include_router(
    teams_router,
    prefix="/api/v1/organizations",
    tags=["teams and routing"],
)
app.include_router(
    joining_organization_router,
    prefix="/api/v1/organizations",
    tags=["joining"],
)
app.include_router(joining_me_router)
app.include_router(joining_public_router)
app.include_router(
    scopes_router,
    prefix="/api/v1/organizations",
    tags=["working areas"],
)
app.include_router(
    positions_router,
    prefix="/api/v1/organizations",
    tags=["positions and templates"],
)
app.include_router(
    owner_router,
    prefix="/api/v1/organizations",
    tags=["owner and support access"],
)


def _mount_frontend(dist_dir) -> None:
    """Serve the built single-page app (production) after all API routes."""
    dist = dist_dir.resolve()
    index = dist / "index.html"
    if not index.is_file():
        logger.warning("FRONTEND_DIST_DIR %s has no index.html; website not served", dist)
        return
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


if settings.frontend_dist_dir is not None:
    _mount_frontend(settings.frontend_dist_dir)
