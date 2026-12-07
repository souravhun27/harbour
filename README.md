# Harbour

> **Deploy for free:** see [DEPLOY_FREE.md](DEPLOY_FREE.md) (Render + free PostgreSQL + Brevo email; keeps invites and accounts across restarts).
>
> **Quick start:** see [RUNNING.md](RUNNING.md) for current setup and run steps. Paths below that mention `D:\Capstone` refer to an earlier checkout location — use `D:\PROJECTS\Harbour`.


Harbour is a Building and Space Operations Platform for multiple building and space operating models. Phase 1 established the FastAPI health endpoint and React smoke-test page. Phase 2 added the relational data foundation and schema migrations. Phase 3 added registration, login, signed access tokens, platform administrator bootstrap, and authentication dependencies. Phase 4 added organization settings and lifecycle APIs, scoped membership management, platform organization administration, and multi-tenant checks. Phase 5 added tenant-safe maintenance requests, assignments, work notes, and a transactional status timeline. Phase 6 added the responsive public site and API-backed account access and registration. Phase 7 added role-based dashboards, Phase 8 added manager assignment and staff work-management experiences, Phase 9 added shared-space bookings and organization information, Phase 10 added organization-scoped announcements and in-app notifications, Phase 11 added private maintenance attachments and manager-managed room/asset QR codes, and Phase 12 added resident request history and staff assignment history.

## Current scope

Implemented in this phase:

- FastAPI service with configurable title/version, explicit local CORS origins, and a generic unexpected-error response.
- Public health endpoint at `/api/v1/health`.
- React + strict TypeScript + Vite public website, sign-in and registration forms, and authenticated workspace shell.
- Shared typed frontend API client, tab-scoped session handling, and frontend component/API integration tests.
- Role-based resident, maintenance staff, organization manager, and platform administrator dashboards, using server-enforced organization scoping.
- A paginated manager maintenance queue with server-side filters, eligible same-organization staff assignment/reassignment, unassignment, and request history.
- A staff work queue with active assignments and read-only completed/cancelled assignment history, including server-side search, location, status, priority, and completion-date filters.
- Organization-scoped announcements with manager-created drafts, audience targeting, previews, publish/archive lifecycle, and resident/staff feeds.
- In-app notifications for announcement publication, maintenance assignment/status events, and supported booking decisions/cancellations; recipient-scoped unread counts and read state.
- Shared-shell notification center with safe internal navigation and organization-aware counts.
- Resident maintenance-request creation and detail views with private attachment upload, preview, and download; manager/staff attachment access follows request visibility and upload rules.
- Resident maintenance request search, status filtering, pagination, chronological status/assignment/work-note timeline, completion details, and confirmed cancellation for eligible requests.
- Manager-controlled local QR generation for rooms and assets, protected PNG retrieval, revocation, and authenticated resource resolution with resident issue-report deep links.
- Private local file storage with MIME signature checks, extension validation, per-file/request limits, SHA-256 duplicate prevention, and audit events.
- SQLAlchemy 2.x models for organizations, identities, memberships and the planned operational records.
- Alembic initial schema migration, configurable SQLite connection/session setup, and database integrity tests.
- Argon2 password hashing, JWT login, organization-creating registration, `/me`, client-discard logout, and database-backed authorization dependencies.
- Idempotent CLI provisioning of a platform administrator, represented separately from organization membership.
- Organization lifecycle/settings APIs, manager-scoped membership management, platform-admin lifecycle controls, and additive JSON settings migration.
- Maintenance request creation, resident/staff/manager visibility, manager assignment and reassignment, staff lifecycle actions, append-only work notes, and status-history migration.
- Pinned backend/frontend dependencies, local environment examples, tests, and setup instructions.

Not implemented yet: invitations or joining existing organizations, membership/settings screens, analytics, antivirus scanning, cloud storage, AI, or PostgreSQL deployment. Attachments and generated QR images are stored locally in a private directory; they are not served as static files. Notifications are in-app only; scheduled announcements, real-time delivery, email, SMS, WhatsApp, and push delivery are not implemented. Published announcement content cannot be edited or unarchived; managers can pin/unpin and archive published items. Room and asset names are not included in the maintenance API, so the workspace displays their IDs. No map, GPS, geolocation, or interactive floor plan is included.

## Prerequisites

The foundation was verified with:

- Python 3.13.9
- Node.js 24.14.0
- npm 11.9.0

Other versions may work, but have not been verified for this project.

## Configure the API

The example files contain only non-sensitive local settings and blank secret placeholders. Never put production secrets in them.

### Windows PowerShell

```powershell
cd D:\Capstone\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks virtual-environment activation, either allow scripts for the current user according to your environment policy, or call the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

The API reads `backend/.env`. `FRONTEND_ORIGINS` is a comma-separated list of allowed browser origins. If Vite uses a different port, update this value to the exact frontend origin; do not use `*`. `DATABASE_URL` defaults to `sqlite:///./harbour.db`, relative to the backend working directory shown in these commands. Before using auth endpoints locally, configure a unique random JWT signing key as described below; the API intentionally does not provide a default signing secret.

## Start the API

From `D:\Capstone\backend` in PowerShell, or `backend/` on macOS/Linux:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

Open:

- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

The health check returns `{"status":"ok","service":"harbour-api"}`. It does not call a database or another external service.

## Test the API

From the backend directory with the virtual environment active:

```powershell
python -m pytest -q
```

```bash
python -m pytest -q
```

Tests cover the health/authentication/organization APIs, database models and constraints, cross-organization foreign keys, UTC timestamps, RBAC, tenant isolation, and fresh-database Alembic migrations. API and migration tests use temporary databases and do not modify your development database.

## Database models

The database is not created automatically when the API starts. Schema changes are applied only by Alembic. Phase 3 adds migration `4a91c6ef0d32` after the Phase 2 initial schema; Phase 4 adds migration `78bd12a04f63`, adding `organizations.settings` with an empty-object default; Phase 5 adds migration `9f12a0c6d4b7` for maintenance status history; Phase 9 adds `c582bd71f4a9`; Phase 10 adds `a7c2b9103e5f`; and Phase 11 adds `d31f8b72c4a6` for request attachments and private QR image references. Existing migrations are not rewritten.

### Model inventory

| Model | Purpose and relationships |
| --- | --- |
| `Organization` | Customer organization; has memberships and validated JSON settings (`timezone`, `default_language`, `contact_email`). Organization types are a constrained shared enum. |
| `User` | Login identity; can have memberships in multiple organizations. Email is trimmed/lowercased by the ORM and protected by unique and case-insensitive unique database indexes. Platform administrator status is a separate boolean, not an organization role. |
| `OrganizationMembership` | Links a user to an organization with `RESIDENT`, `STAFF`, or `MANAGER` role and active/inactive status. Unique per organization/user. Platform `ADMIN` is not a membership role. |
| `Room` | Accommodation or shared space. `amenities` is JSON for portable structured attributes; capacity must be a positive integer when supplied and is required for accommodation rooms. |
| `Asset` | Maintainable equipment, optionally assigned to a room in the same organization. Retired status preserves history. |
| `MaintenanceRequest` | Reported issue with creator, optional room/asset, status, priority and completion time. Creator/room/asset must match the organization. |
| `MaintenanceAssignment` | Assignment/reassignment history. One current assignment per request is identified by `ended_at IS NULL`; prior assignments remain. Request, active staff membership, and assigning manager are validated and organization-bound. |
| `WorkNote` | Append-oriented maintenance notes with request and author references bound to the same organization. |
| `MaintenanceRequestStatusHistory` | Append-only status timeline; request, actor membership, organization, prior/new statuses, timestamp, and optional note are stored for each successful transition. |
| `RoomBooking` | Shared-space reservation with UTC start/end, attendee count and status. Time range and positive attendee count are database-checked. Overlap prevention is explicitly deferred to the future booking service (Phase 6). |
| `Notification` | In-app notification; `read_at IS NULL` means unread. Organization recipients are membership-bound. Nullable unique event keys prevent duplicate event notifications; only server-generated internal destinations are stored. |
| `Announcement` | Organization announcement with draft/published/archived lifecycle, validated category and audience, optional pin and expiry, and publication timestamp. |
| `AuditLog` | Append-oriented action record. Null organization/actor is reserved for legitimate system-level events. Do not store passwords, tokens, or unnecessary sensitive data. |
| `FileMetadata` | Organization-bound maintenance attachment metadata; file bytes remain outside the database in private local storage. Generated keys, per-request uniqueness, uploader membership, and optional request references are constrained. |
| `QRReference` | Room/asset QR descriptor stores a unique token hash, never the raw token. Generic target IDs cannot have ordinary FK integrity, so the QR service verifies resource and organization scope. Possession of a token is not authorization. |

Composite foreign keys protect organization consistency for room/assets, maintenance creators/resources, assignments, work notes, bookings, notifications, announcements, audit actors, file uploaders, attachment requests, and QR creators. SQLite foreign keys are enabled for every SQLAlchemy-managed connection. The Phase 10 migration maps legacy announcements with a publication timestamp to `PUBLISHED` and those without one to `DRAFT`; category and audience default to `GENERAL` and `ALL`.

### Database URL and migrations

From `D:\Capstone\backend` after copying the environment example and activating `.venv`:

```powershell
$env:DATABASE_URL = "sqlite:///./harbour.db"
python -m alembic upgrade head
python -m alembic current
```

On macOS/Linux:

```bash
export DATABASE_URL=sqlite:///./harbour.db
python -m alembic upgrade head
python -m alembic current
```

`upgrade head` creates the database directory if needed and applies the migration without dropping existing tables or recreating the database. Before using a path that already exists, verify it is the intended database and back it up. Do not point migration tests at your development database.

Alembic imports every model from `app.db.models`; its initial revision is under `backend/alembic/versions`. To review schema changes before applying them, run `python -m alembic revision --autogenerate -m "describe change"` and inspect the generated revision. SQLite expression-index reflection has limitations, so review migrations containing the case-insensitive email index manually. Downgrade is for controlled rollback only: the initial revision drops the schema and therefore must not be run against a database whose contents need to be retained.

### Inspect SQLite

With the API's configured engine:

```powershell
@'
from app.db.session import engine
with engine.connect() as connection:
    print("foreign_keys =", connection.exec_driver_sql("PRAGMA foreign_keys").scalar())
    print(connection.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).all())
'@ | python -
```

Expected: `foreign_keys = 1`, the 15 domain tables, and `alembic_version`. The application does not run `create_all()` on startup.

## Phase 10: Announcements and notifications

Announcements are organization-specific. Only a manager with an active membership in that organization can create or edit drafts, publish, or archive. Residents, staff, and managers see only active, unexpired announcements targeted to their audience. Platform administrator status alone does not grant organization manager permissions. Published announcements are immutable and cannot be unarchived. Expiration is supported; scheduled publishing is intentionally omitted because no persistent scheduler exists.

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/api/v1/organizations/{organization_id}/announcements` | Active member; visible audience only; paginated and optionally category-filtered |
| `GET` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}` | Active member; only if published and audience-eligible |
| `GET` | `/api/v1/organizations/{organization_id}/announcements/manage` | Active organization manager; optional status filter |
| `POST` | `/api/v1/organizations/{organization_id}/announcements` | Active organization manager; creates a draft |
| `PATCH` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}` | Active organization manager; draft only |
| `POST` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}/publish` | Active organization manager; draft publication is idempotent |
| `POST` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}/archive` | Active organization manager; archives a draft or published item |
| `POST` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}/pin` | Active organization manager; pins a non-archived item |
| `POST` | `/api/v1/organizations/{organization_id}/announcements/{announcement_id}/unpin` | Active organization manager; idempotently removes its pin |
| `GET` | `/api/v1/organizations/{organization_id}/notifications` | Active member; authenticated recipient only |
| `GET` | `/api/v1/organizations/{organization_id}/notifications/unread-count` | Active member; organization-scoped count |
| `PATCH` | `/api/v1/organizations/{organization_id}/notifications/{notification_id}/read` | Authenticated recipient; idempotent |
| `POST` | `/api/v1/organizations/{organization_id}/notifications/read-all` | Authenticated recipient; organization-scoped |

Notification events are created in the same database transaction as the related publication, maintenance assignment/status transition, or booking decision/cancellation. Announcement recipients are selected in 500-membership batches; each recipient/event pair has a unique event key. The publication timestamp and notifications commit together. Internal notification destinations are generated by the service from an allowlist, never accepted from the client. The notification center loads on organization change, window focus, and explicit refresh; it does not poll or use external delivery.

Supported triggers:

- Publishing notifies active eligible members other than the publishing manager.
- Assignment and reassignment notify the newly assigned active staff member; important maintenance status transitions notify the active requester, except when the requester performed the action.
- Booking approval, rejection, and manager cancellation notify the active requester. A requester cancellation notifies active managers other than the actor.

### Phase 10 verification (Windows PowerShell)

Run these commands from the stated directories. Confirm `DATABASE_URL` points to the intended local SQLite database before applying migrations. Do not overwrite a configured database URL or migrate a database you have not backed up.

```powershell
cd D:\Capstone\backend
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest -q tests\test_announcements_notifications.py tests\test_migrations.py
.\.venv\Scripts\python.exe -m pytest -q
```

Start the API in one PowerShell window:

```powershell
cd D:\Capstone\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

Verify health and authentication enforcement in another window. The organization ID can be read from the authenticated `/api/v1/organizations/me` response; the unauthenticated request should return `401`.

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/v1/health
curl.exe -i http://127.0.0.1:8001/api/v1/organizations/1/announcements
```

Start the frontend in another PowerShell window. The checked-in example CORS allowlist includes both loopback forms for Vite's default port, `5173`; if you choose a different port, add that exact origin to `FRONTEND_ORIGINS` in the backend `.env`.

```powershell
cd D:\Capstone\frontend
$env:VITE_API_BASE_URL = "http://127.0.0.1:8001/api/v1"
npm test
npm run build
npm run dev -- --host 127.0.0.1 --port 5173
```

The frontend package has no lint script. Dependencies are already represented by the existing lockfile; do not reinstall unless npm reports a missing package.

### Phase 10 manual browser checklist

1. Sign in as a manager and open **Manage announcements**.
2. Create a draft and verify that an ordinary member cannot see it.
3. Edit the draft and inspect its preview.
4. Publish to all active members.
5. Confirm eligible members see the announcement and receive an in-app notification.
6. Confirm users outside the selected audience do not see the announcement or receive its publication notification.
7. Sign in as a resident and open the announcement details.
8. Mark a notification as read and verify the unread count decreases.
9. Mark all notifications as read and verify other users' counts remain unchanged.
10. Assign or reassign maintenance work and verify only the newly assigned staff member is notified.
11. Change maintenance status and verify the requester is notified when eligible.
12. Approve or reject a booking and verify the requester is notified; cancel as the requester and verify active managers are notified.
13. Try to access another user's notification and another organization's announcement.
14. Attempt manager-only actions as a resident and as staff.
15. Retry publication and verify that no duplicate notifications appear.
16. Exercise empty, loading, server-error, and expired-session states.
17. Inspect responsive layouts at approximately 375 px, 768 px, 1280 px, and 1440 px.
18. Use only the keyboard to operate navigation, forms, preview, notification actions, and Escape-to-close behavior; check focus visibility and screen-reader announcements.
19. Inspect browser console and network responses for errors, unexpected data, or authorization leaks.
20. Recheck representative Phase 1–9 login, maintenance, booking, and organization-information workflows.

## Organization lifecycle and tenant access

Organization types are shared configuration identifiers, validated by the existing `OrganizationType` enum: `HOSTEL`, `RESIDENTIAL`, `HOTEL`, `COWORKING`, `HEALTHCARE`, and `OTHER`. They select an organization category only; they do not activate separate product code or imply that industry-specific workflows exist. The existing enum remains the canonical type list so schema validation and model constraints cannot diverge.

`POST /api/v1/organizations` requires an authenticated platform administrator or a user who is already an active manager in an active organization. The caller becomes an active manager of the newly created organization. Names and optional slugs are normalized/validated; duplicate slugs return `409`. Residents, staff, unauthenticated clients, and members without manager privileges cannot create organizations. The initial manager and organization are committed together. Platform admins may create organizations and are made their initial manager too.

Phase 3 public registration is unchanged: it still creates a new organization and its first membership; it never joins an existing organization. This phase adds no invitation or arbitrary organization-join endpoint. Manager-created organizations are a separate authenticated action.

Every ordinary organization detail/settings/member lookup is scoped by the authenticated user's active membership in that organization. Requests for another tenant return `404` to avoid disclosing whether an organization or membership exists. Managers can modify their organizations and manage memberships in that tenant only. Residents and staff can view basic details/settings when they are active members but cannot edit settings or manage members. Platform administrators use the separate `/api/v1/admin/organizations` APIs; they can inspect inactive organizations and reactivate them.

Organization settings are constrained to:

- `timezone`: valid IANA timezone; defaults to `UTC`.
- `default_language`: a short language tag such as `en` or `en-US`; defaults to `en`.
- `contact_email`: optional normalized email address.

No arbitrary JSON, status, role, membership IDs, or admin/security flags are accepted as settings. General organization detail updates are limited to the name, supported type and slug.

Organization endpoints:

| Method and path | Permission | Behavior |
| --- | --- | --- |
| `POST /api/v1/organizations` | Existing active manager or platform admin | Create an organization; caller is its initial manager |
| `GET /api/v1/organizations/me` | Authenticated | List the caller's own organization memberships |
| `GET /api/v1/organizations/{id}` | Active member or platform admin | View basic organization details and member counts |
| `PATCH /api/v1/organizations/{id}` | Manager of that organization or platform admin | Update name, slug or organization type |
| `GET /api/v1/organizations/{id}/settings` | Active member or platform admin | Read validated settings |
| `PATCH /api/v1/organizations/{id}/settings` | Manager of that organization or platform admin | Update supported settings |
| `GET /api/v1/organizations/{id}/members` | Manager of that organization or platform admin | List organization memberships |
| `PATCH /api/v1/organizations/{id}/members/{membership_id}` | Manager of that organization or platform admin | Change membership role among `RESIDENT`, `STAFF`, `MANAGER` |
| `POST /api/v1/organizations/{id}/members/{membership_id}/deactivate` | Manager of that organization or platform admin | Deactivate a membership without deleting it |
| `POST /api/v1/organizations/{id}/members/{membership_id}/reactivate` | Manager of that organization or platform admin | Reactivate a membership |
| `GET /api/v1/admin/organizations` | Platform admin | Paginated platform-wide list and membership counts |
| `GET /api/v1/admin/organizations/{id}` | Platform admin | Inspect active or inactive organization details |
| `PATCH /api/v1/admin/organizations/{id}/status` | Platform admin | Activate/deactivate without deleting data |

Membership IDs are always looked up together with their organization ID. Managers cannot alter their own role/status through membership endpoints, assign the platform `ADMIN` privilege, or remove/demote the last active manager. A second manager must be active before the current last manager can be transferred. Inactive organizations are hidden from ordinary members and available through platform-admin inspection/recovery endpoints; memberships are retained during organization deactivation.

Example manager-created organization:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/organizations `
  -H "Authorization: Bearer <manager-token>" `
  -H "Content-Type: application/json" `
  -d '{"name":"Harbour Offices","organization_type":"COWORKING"}'
```

Representative response:

```json
{
  "id": 18,
  "name": "Harbour Offices",
  "slug": "harbour-offices",
  "organization_type": "COWORKING",
  "is_active": true,
  "settings": {
    "timezone": "UTC",
    "default_language": "en",
    "contact_email": null
  },
  "member_count": 1,
  "active_manager_count": 1,
  "created_at": "2026-10-13T12:00:00Z",
  "updated_at": "2026-10-13T12:00:00Z"
}
```

Example settings update:

```powershell
curl.exe -X PATCH http://127.0.0.1:8000/api/v1/organizations/18/settings `
  -H "Authorization: Bearer <manager-token>" `
  -H "Content-Type: application/json" `
  -d '{"timezone":"America/Los_Angeles","default_language":"en-US"}'
```

Representative member role change:

```powershell
curl.exe -X PATCH http://127.0.0.1:8000/api/v1/organizations/18/members/24 `
  -H "Authorization: Bearer <manager-token>" `
  -H "Content-Type: application/json" `
  -d '{"role":"STAFF"}'
```

Run the isolated organization and migration tests with:

```powershell
python -m pytest tests\test_organizations.py -q
python -m pytest tests\test_migrations.py -q
```

## Authentication and authorization

Authentication uses Argon2 password hashes and signed HS256 JWT access tokens. Tokens contain only `sub` (user ID), `iat`, and `exp`; each authenticated request reloads the user from the database, so disabled/deleted users stop authenticating immediately. Organization roles (`RESIDENT`, `STAFF`, `MANAGER`) stay in organization memberships. Platform administrator privilege is a separate `users.is_platform_admin` flag. The reusable `get_current_user`, `require_platform_admin`, and `require_organization_role(...)` dependencies check current database state rather than trusting roles in a token.

### Configure auth secrets

Generate a private local secret in PowerShell and place the output in `backend/.env` (never commit it):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set:

```dotenv
JWT_SECRET_KEY=<unique-output-of-the-command-above>
ACCESS_TOKEN_EXPIRE_MINUTES=30
```

`JWT_SECRET_KEY` must contain at least 32 bytes. There is no source-code fallback; login returns a service-unavailable response if it is missing or too short. Production must use a secret manager or securely provisioned environment variable, not a checked-in file. Changing the signing key invalidates all outstanding access tokens. Tokens expire after the configured lifetime (1-1440 minutes; default 30 minutes).

### Register and log in

Public registration creates a *new* organization, user, and active membership in one transaction. It requires the organization name/type and requested organization role. It never accepts an existing organization ID, membership status, password hash, or admin flag. This intentionally does not provide joining an existing organization: invitation/approval flows are not defined in the current model and must be designed separately. Anyone can create a new isolated organization with one of the three membership roles; rate limiting and abuse prevention remain production-hardening work.

Example registration:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/register `
  -H "Content-Type: application/json" `
  -d '{"full_name":"Sam Example","email":"sam@example.test","password":"a-long-example-passphrase","organization_name":"North House","organization_type":"HOSTEL","membership_role":"MANAGER"}'
```

Representative response (`201 Created`):

```json
{
  "id": 12,
  "full_name": "Sam Example",
  "email": "sam@example.test",
  "organization": {
    "id": 4,
    "name": "North House",
    "role": "MANAGER",
    "status": "ACTIVE"
  }
}
```

Example login:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/login `
  -H "Content-Type: application/json" `
  -d '{"email":"sam@example.test","password":"a-long-example-passphrase"}'
```

Representative response (`200 OK`; token value is abbreviated):

```json
{
  "access_token": "<signed-token>",
  "token_type": "bearer",
  "expires_in": 1800
}
```

Use the token on protected endpoints with `Authorization: Bearer <access_token>`. Example current-user request:

```powershell
curl.exe http://127.0.0.1:8000/api/v1/auth/me `
  -H "Authorization: Bearer <access-token>"
```

`/api/v1/auth/me` returns safe profile fields, the separate `is_platform_admin` boolean, and all of the current user's memberships (including inactive membership status); it never returns password hashes or other secret credentials. The admin boolean is only a frontend routing hint: platform administrator endpoints still enforce authorization on the server. Invalid or missing credentials return `401`; valid credentials without permission return `403`.

`POST /api/v1/auth/logout` is an authenticated client-discard contract only. It does not revoke a stateless token; the frontend/client must delete its stored token. The token remains valid until expiry unless the account is disabled/deleted or the signing key is rotated. No refresh tokens or server-side token blacklist are implemented.

### Provision the first platform administrator

Apply migrations first. Set both `ADMIN_EMAIL` and `ADMIN_PASSWORD` in the operator's environment or local untracked `backend/.env`; use a unique password of 12-128 characters. Then run from `backend/`:

```powershell
python -m alembic upgrade head
python -m app.cli bootstrap-admin
```

The command is idempotent. It creates a platform administrator if the email is new; when the email belongs to an existing account, it grants the platform flag without changing that user's password. It never resets an existing password on startup, and there is no public admin-creation endpoint. For rotation, use the organization's approved operator password-reset process (no self-service reset endpoint is implemented), then update the protected secret store; rerunning bootstrap will not rotate it. A `MANAGER` membership does not grant platform admin access.

### Authentication security limitations

- There is no rate limiting, email verification, password recovery/reset, refresh-token rotation, token revocation list, or MFA. Add rate limiting and account-abuse monitoring before public production exposure.
- Registration supports creating new organizations only; invitations and joining an existing organization are not implemented.
- Login and register return generic conflict/credential messages where appropriate; API logs never intentionally include passwords, token values, or signing keys.
- Logout does not invalidate an issued token. Keep access-token lifetime short and discard it on the client.
- Protect `JWT_SECRET_KEY`, `ADMIN_PASSWORD`, environment files, logs, and backups. Rotate the JWT key to invalidate all active tokens.
- Authorization helpers are infrastructure for future routes; no business APIs are added in this phase.

Run authentication tests in isolation with:

```powershell
python -m pytest tests\test_auth.py -q
python -m pytest tests\test_migrations.py -q
python -m pytest -q
```

To rerun particular integrity checks:

```powershell
python -m pytest tests\test_models.py::test_organization_slug_is_normalized_and_unique -q
python -m pytest tests\test_models.py::test_user_email_is_normalized_and_unique_even_for_direct_sql -q
python -m pytest tests\test_models.py::test_asset_cannot_reference_room_in_another_organization -q
python -m pytest tests\test_models.py::test_maintenance_request_cannot_cross_organization -q
python -m pytest tests\test_models.py::test_assignment_cannot_use_membership_from_another_organization -q
python -m pytest tests\test_models.py::test_booking_cannot_reference_room_from_another_organization -q
```

Each test creates a temporary database and does not write to `harbour.db`.

### SQLite limitations

SQLite is appropriate for local development and tests but has different locking, concurrency, type, and migration behavior from PostgreSQL. UTC-aware datetimes are normalized to UTC and stored without offsets by SQLite; the SQLAlchemy type restores UTC awareness on reads. Booking overlap and capacity rules require transactional application logic and are not enforced by this schema. Before production multi-user operation or a PostgreSQL move, plan a migration and test concurrent booking behavior on the production database engine.

## Phase 5: maintenance requests

Maintenance endpoints are under `/api/v1/organizations/{organization_id}/maintenance-requests`. Requests require an active user, active organization, and active membership in that organization. A platform administrator flag by itself does not grant maintenance access.

| Role | Visibility and actions |
| --- | --- |
| Resident | Create requests, read their own requests, add notes to visible requests, cancel their own `OPEN` or `ASSIGNED` requests, and edit their own `OPEN` request details. Priority uses the server default `MEDIUM`; residents cannot set it or complete work. |
| Staff | Read requests with a current assignment to their own active staff membership; start, hold, resume, complete, or cancel their assigned work; add notes. Staff cannot assign work or see an unassigned organization-wide queue. |
| Manager | Read all requests in their organization; set priority, assign/reassign/unassign eligible staff, add notes, update nonterminal requests, and cancel requests in states where cancellation is allowed. |

Categories are extensible organization-supplied labels, not a hardcoded industry taxonomy. Priority is `LOW`, `MEDIUM`, `HIGH`, or `URGENT`: `LOW` is routine/plannable, `MEDIUM` is standard work, `HIGH` needs prompt attention, and `URGENT` flags a critical service disruption for immediate review. These labels do not define response-time guarantees and are not a substitute for emergency services. Initial request status is `OPEN`; completion time is set only when work reaches `COMPLETED`. A status-history row is written in the same transaction as each successful transition; the initial `OPEN` row records request creation. Failed transitions do not add history.

| Current status | Allowed next status | Who may perform the transition |
| --- | --- | --- |
| `OPEN` | `ASSIGNED`, `CANCELLED` | Manager assigns; resident owner or manager cancels |
| `ASSIGNED` | `IN_PROGRESS`, `OPEN`, `CANCELLED` | Assigned staff starts; manager unassigns to reopen; resident owner or manager cancels |
| `IN_PROGRESS` | `ON_HOLD`, `COMPLETED`, `CANCELLED` | Currently assigned staff starts the action; manager or assigned staff may cancel |
| `ON_HOLD` | `IN_PROGRESS`, `CANCELLED` | Currently assigned staff resumes; manager or assigned staff may cancel |
| `COMPLETED` | None | Terminal |
| `CANCELLED` | None | Terminal |

Hold requires a nonblank reason. Completion accepts an optional note. Transition and work notes are append-only; users cannot edit or delete another person's note. Reassignment ends the old assignment row and creates a new one; it never deletes assignment history. The API does not yet send notifications or accept attachments.

### Request examples

Use fake development accounts already provisioned as a resident, manager, and staff member in an organization. This phase does not add an invitation or membership-creation endpoint, so public registration alone cannot create a multi-role test organization. The isolated smoke script below seeds those test roles automatically. For Swagger, open `http://127.0.0.1:8000/docs`, expand **POST `/api/v1/auth/login`**, submit the appropriate development account, copy the returned `access_token`, choose **Authorize**, and enter `Bearer <access-token>`. Then use organization IDs from `/api/v1/auth/me`; manager assignment IDs come from `GET /api/v1/organizations/{id}/members`.

PowerShell login helpers (replace the `.test` accounts with your fake development accounts):

```powershell
$residentLogin = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/auth/login" `
  -ContentType "application/json" `
  -Body '{"email":"resident@example.test","password":"fake-local-password"}'
$headers = @{ Authorization = "Bearer $($residentLogin.access_token)" }

$managerLogin = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/auth/login" `
  -ContentType "application/json" `
  -Body '{"email":"manager@example.test","password":"fake-local-password"}'
$managerHeaders = @{ Authorization = "Bearer $($managerLogin.access_token)" }

$staffLogin = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/auth/login" `
  -ContentType "application/json" `
  -Body '{"email":"staff@example.test","password":"fake-local-password"}'
$staffHeaders = @{ Authorization = "Bearer $($staffLogin.access_token)" }
```

Resident creates a request (`created_by`, `status`, timestamps, and organization are server-controlled):

```powershell
$organizationId = 18
$request = Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/organizations/$organizationId/maintenance-requests" `
  -Headers $headers -ContentType "application/json" `
  -Body '{"title":"Leaking sink","description":"Water is dripping below the kitchen sink.","category":"PLUMBING","priority":"MEDIUM"}'
$request
```

Manager assigns it to an active staff membership:

```powershell
$requestId = $request.id
$staffMembershipId = 24
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/organizations/$organizationId/maintenance-requests/$requestId/assignments" `
  -Headers $managerHeaders -ContentType "application/json" `
  -Body (@{staff_membership_id=$staffMembershipId} | ConvertTo-Json)
```

Assigned staff starts, holds, resumes, and completes work:

```powershell
$requestPath = "http://127.0.0.1:8000/api/v1/organizations/$organizationId/maintenance-requests/$requestId"
Invoke-RestMethod -Method Post -Uri "$requestPath/start" -Headers $staffHeaders
Invoke-RestMethod -Method Post -Uri "$requestPath/hold" -Headers $staffHeaders `
  -ContentType "application/json" -Body '{"note":"Waiting for a replacement seal."}'
Invoke-RestMethod -Method Post -Uri "$requestPath/resume" -Headers $staffHeaders `
  -ContentType "application/json" -Body '{}'
Invoke-RestMethod -Method Post -Uri "$requestPath/complete" -Headers $staffHeaders `
  -ContentType "application/json" -Body '{"note":"Seal replaced and leak checked."}'
```

List filters include `status`, `priority`, `category`, `room_id`, `asset_id`, timezone-aware `created_from`/`created_to`, and `assigned_staff_id`; pagination uses `limit` (1-100, default 25) and `offset` (default 0), with stable `created_desc` or `created_asc` ordering. Example: `GET /api/v1/organizations/18/maintenance-requests?status=OPEN&priority=HIGH&limit=25&offset=0`. Details include chronologically ordered `status_history` and `work_notes`; `GET /api/v1/organizations/{id}/maintenance-requests/{request_id}/timeline` returns the status history only.

### Phase 5 verification on Windows

Run from PowerShell. The existing environment is `D:\Capstone\backend\.venv`; no new environment is needed:

```powershell
Set-Location D:\Capstone\backend
.\.venv\Scripts\Activate.ps1
python -m pip check
```

`pip check` should report no broken requirements. Tests use isolated temporary databases. Run the maintenance API tests, all backend tests, and the standalone smoke workflow:

```powershell
python -m pytest tests\test_maintenance.py -q
python -m pytest -q
python scripts\maintenance_smoke.py
```

Successful pytest commands exit with code 0 and show passed counts. The smoke command migrates a newly created temporary SQLite database, seeds fake organizations/users, signs in through the real login endpoint, verifies assignment and the status sequence, then removes only its temporary directory. It never writes to `harbour.db` or prints credentials/tokens. There is no configured backend linter or formatter. The frontend is unchanged; its optional regression build is `Set-Location D:\Capstone\frontend; npm run build`.

Before checking or applying migrations, verify the actual backend directory and database configuration. From `D:\Capstone\backend`, inspect only the `DATABASE_URL` entry in `.env` and any process override:

```powershell
Set-Location D:\Capstone\backend
if (Test-Path .env) {
  Select-String -Path .env -Pattern '^DATABASE_URL='
} else {
  Write-Output 'No backend .env file; Harbour uses its configured default unless the process sets DATABASE_URL.'
}
$env:DATABASE_URL
```

The process environment overrides `.env`; when neither supplies a URL, Harbour defaults to the `harbour.db` file under `backend`. Do not paste a URL containing credentials into logs or chat. Confirm the selected file is the intended local development database and not a production/shared database before applying a migration. Then inspect the revision and history; only after that confirmation, apply pending changes and verify the revision:

```powershell
python -m alembic current
python -m alembic history
python -m alembic upgrade head
python -m alembic current
```

The Phase 5 migration `9f12a0c6d4b7` adds the append-only status-history table and index, and seeds one current-status snapshot for any pre-existing request. It does not rewrite or drop existing tables. Previous transitions cannot be reconstructed for records created before this feature. Fresh-database migration verification is covered by the test suite and smoke script; do not use a real development database for test mutations.

Start the API from `D:\Capstone\backend` with `.\.venv\Scripts\Activate.ps1` followed by `uvicorn app.main:app --reload --port 8000`; stop it with **Ctrl+C**. Verify health in a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

Expected response: HTTP `200` and `status: ok`, `service: harbour-api`. In Swagger, log in to a fake development account, authorize with the Bearer token, create a request, retrieve its detail and timeline, attempt completion before the assigned staff starts (expect `409`), and try reading the request as a member of another organization (expect `404`). This Phase 5 API is backend-only; it does not change the frontend.

### Manual Phase 5 checklist

Use only fake accounts and organizations in a development environment:

1. Create a request as a resident; expect `201` and `OPEN`.
2. Retrieve the resident's request; expect details and an initial `OPEN` timeline row.
3. Try retrieving another resident's private request; expect `404`.
4. List as manager; expect all requests in that manager's organization.
5. Assign an active same-organization staff membership; expect `ASSIGNED`.
6. Start work as the assigned staff member; expect `IN_PROGRESS`.
7. Hold with a reason and resume as the assigned staff member; expect `ON_HOLD`, then `IN_PROGRESS`.
8. Complete as assigned staff; expect `COMPLETED`, a timestamp, and the full timeline.
9. Attempt a prohibited transition; expect `409` and no added history row.
10. Try cross-organization access; expect `404`.
11. Deactivate an organization and repeat a normal maintenance request; expect `404`.
12. Run `python -m pytest -q`; expect all existing regression tests and Phase 5 tests to pass.

## Phase 6: frontend and authentication

The public site explains the implemented organization and maintenance foundation. Sign-in uses `POST /api/v1/auth/login` followed by `GET /api/v1/auth/me`. Registration creates a **new organization** and its initial manager through `POST /api/v1/auth/register`; the API does not return a token at registration, so the user signs in afterward. The form does not offer joining an existing organization or public role selection.

The protected shell verifies the account before displaying data. Phase 7 adds resident, staff, manager, and platform administrator dashboards that call the existing APIs; the product preview and property drawings on the public site remain labeled illustrative examples, not live tenant data.

The frontend stores the short-lived bearer token in the current tab’s `sessionStorage` and validates it through `/auth/me` on load. This reduces persistence compared with `localStorage` but does not protect the token from same-origin script execution (XSS). The backend logout endpoint does not revoke its stateless JWT; sign-out discards the current tab’s saved token. Tokens can remain usable until they expire or the account/key is invalidated. Use a short token lifetime and apply production XSS protections.

The API base URL defaults to `http://127.0.0.1:8000/api/v1`. To override it, set `VITE_API_BASE_URL` in the frontend process before starting Vite. For example:

```powershell
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000/api/v1"
npm run dev
```

### Frontend tests and production build

Run from `D:\Capstone\frontend`:

```powershell
npm ci
npm test
npm run build
```

Tests cover public navigation, protected-session verification, login, registration payloads/validation, and API error handling at the UI boundary. `npm run build` runs strict TypeScript checking and then creates the production bundle in `frontend\dist`.

### Local authentication API smoke test

Start the backend with a local development database and a configured `JWT_SECRET_KEY`, then run this from `D:\Capstone\frontend` using a **fresh fake development identity**. The script is restricted to `localhost`, `127.0.0.1`, or `::1` over HTTP. It exercises registration, login, `/auth/me`, and logout. It creates an account and organization in the configured local database and leaves them there; it never prints credentials or tokens. Choose an unused email each run because there is no account deletion or test cleanup endpoint.

```powershell
$env:HARBOUR_SMOKE_EMAIL = "harbour-smoke-unique@example.test"
$env:HARBOUR_SMOKE_PASSWORD = "fake-local-password-12"
$env:HARBOUR_SMOKE_ORGANIZATION = "Harbour Smoke Workspace"
node .\scripts\api-smoke.mjs
```

To use another local API URL, set `HARBOUR_API_BASE_URL`, for example `http://127.0.0.1:8000/api/v1`. The smoke script intentionally refuses non-loopback hosts.

### Phase 6 manual browser checklist

1. Start the backend and frontend in separate terminals, then open `http://127.0.0.1:5173`.
2. On the public page, use the navigation and each primary action; confirm the preview is marked illustrative and the links reach their intended sections/routes.
3. Open the mobile navigation, expand/collapse it with keyboard and pointer, and verify `aria-expanded` changes.
4. Register with a new fake account and organization; check required-field and password errors, show/hide password, duplicate-submit prevention, success confirmation, then follow the sign-in link.
5. Sign in with the new account; verify the protected shell appears only after `/auth/me` succeeds and displays the returned profile/membership. Refresh `/app` and confirm the saved tab session is re-verified.
6. Sign out; confirm protected content disappears and the session token is removed from that tab. Remember that API logout does not revoke the JWT.
7. Try a bad password and disconnect/unavailable API scenarios; verify the forms retain entered fields and display a clear error instead of showing a successful state.
8. Check keyboard focus, semantic headings/landmarks, readable text/contrast, and reduced-motion behavior.
9. Inspect at desktop width and narrow widths (including 390px and 320px); verify no page-level horizontal scrolling and usable form/navigation controls.

## Phase 7: role-based dashboards

The authenticated workspace selects active memberships from `GET /api/v1/organizations/me`. The organization selector includes only active memberships in active organizations. Selecting an organization remounts the dashboard so results from the previous organization are cleared. Explicit routes (`/app/resident`, `/app/staff`, `/app/manager`, and `/app/platform`) are checked against the verified profile and active membership before data is shown. These client-side checks are for navigation and clarity; every protected API remains the authorization boundary.

| Dashboard | Data source and scope |
| --- | --- |
| Resident | `GET /api/v1/organizations/{id}/maintenance-requests`; the backend limits visibility to requests created by that resident. Counts use server-side status filters. |
| Staff | The same organization-scoped list endpoint; the backend limits visibility to work currently assigned to the staff member's active membership. The current API does not expose completed assignment history. |
| Organization manager | The organization-scoped list endpoint; the backend returns requests in the manager's active organization. |
| Platform administrator | `GET /api/v1/admin/organizations?limit=20&offset=...`; the backend enforces platform-admin access and returns a paginated directory with exact total, per-organization status and member count. Platform admin does not imply organization-manager access. |

Phase 7 did not create or edit requests, change workflow status, assign staff, manage members/settings, change organization status, or display booking/notification/AI/QR features. Active/inactive platform-wide aggregates are marked unavailable because the paginated API does not provide aggregate status totals; the browser does not scan every organization to estimate them. Room and asset names are also not returned by the maintenance list API, so the dashboard shows IDs where present.

### Phase 7 verification on Windows

Run from PowerShell in the project directories:

```powershell
Set-Location D:\Capstone\frontend
npm test
npm run build

Set-Location D:\Capstone\backend
.\.venv\Scripts\python.exe -m pytest tests\test_auth.py -q
.\.venv\Scripts\python.exe -m pytest -q
```

For browser validation, start the API from `D:\Capstone\backend` with `.\.venv\Scripts\Activate.ps1` and `uvicorn app.main:app --reload --port 8000`. In a second PowerShell terminal, start Vite from `D:\Capstone\frontend` with `npm run dev`. Use only fake development accounts and data:

1. Sign in as a resident, staff member, and organization manager; confirm each sees the matching dashboard and only API-authorized organization data.
2. As staff, confirm the queue describes current assignments and does not claim to show completed assignment history.
3. Sign in as a platform administrator with no active organization membership; confirm `/app` opens the organization directory and page controls use the API's exact total.
4. Sign in as a non-admin manager and open `/app/platform`; confirm access is denied and the platform organization endpoint is not requested.
5. If the account has multiple active organizations, switch between them and confirm the previous organization's results disappear.
6. Check loading, API error/retry, empty, and expired-session states. Confirm the dashboard never displays mock counts or fake recent requests.
7. Check keyboard operation, visible focus, semantic table labels, reduced-motion preference, and layout at 375px, 768px, 1280px, and 1440px. Verify there is no page-level horizontal overflow.

## Phase 8: manager assignments and staff work management

Managers use the active organization queue at `/app/manager`. The UI requests paginated records from `GET /api/v1/organizations/{id}/maintenance-requests` and supports server-side status, priority, category, and assigned-staff filters. Each queue total and page range comes from the API response. Request details include location IDs, assignment history, work notes, and status history.

Eligible assignees are read from the existing manager-only `GET /api/v1/organizations/{id}/members` endpoint. The membership summary now includes `user_is_active`; the interface offers only members whose role is `STAFF`, membership is `ACTIVE`, and account is active. The assignment API independently validates organization, role, membership status, and user activity. Reassignment and unassignment use the existing manager-protected assignment endpoints; prior assignment records remain visible.

Staff use `/app/staff`. The queue remains restricted by the backend to current assignments for the caller's active staff membership; it never requests or displays the unassigned organization queue. Request details show the current assignment, authorized location references, work notes, and chronological status history. Start, hold, resume, complete, cancel, note creation, and manager assignment changes all submit through the typed API client; action availability is based on the current request state, while the backend remains authoritative.

| Workflow | API endpoints |
| --- | --- |
| Manager queue and staff selection | `GET /api/v1/organizations/{id}/maintenance-requests`; `GET /api/v1/organizations/{id}/members` |
| Request detail | `GET /api/v1/organizations/{id}/maintenance-requests/{request_id}` |
| Assign / reassign / unassign | `POST .../{request_id}/assignments`; `POST .../{request_id}/unassign` |
| Staff lifecycle | `POST .../{request_id}/start`, `/hold`, `/resume`, `/complete`, `/cancel` |
| Work notes | `POST .../{request_id}/notes` |

The detail API already embeds chronologically ordered work notes and status history, so the UI reads them with the request detail rather than making duplicate timeline requests. Hold requires a nonblank reason; completion and cancellation accept optional notes. Completion/cancellation are confirmed before submission. Managers may view request notes/history but do not receive staff lifecycle controls. Residents and platform administrators do not receive the manager/staff interface from their route.

### Phase 8 verification on Windows

Run from PowerShell in the listed directories:

```powershell
Set-Location D:\Capstone\frontend
npm test -- src/pages/MaintenanceWorkflows.test.tsx
npm test
npm run build

Set-Location D:\Capstone\backend
.\.venv\Scripts\python.exe -m pytest tests\test_organizations.py tests\test_maintenance.py -q
.\.venv\Scripts\python.exe -m pytest -q
```

There is no separate lint script in `frontend\package.json`; `npm run build` runs `tsc --noEmit` before Vite. To start the local API from `D:\Capstone\backend`, activate the existing environment and use `uvicorn app.main:app --reload --port 8000`. Confirm `Invoke-RestMethod http://127.0.0.1:8000/api/v1/health` returns `status: ok`. In another terminal, run `npm run dev` from `D:\Capstone\frontend` and open `http://127.0.0.1:5173`.

Manual validation should use dedicated local test data and fake accounts only:

1. As an organization manager, open `/app/manager`; verify the queue totals and paging match server responses, then filter by status, priority, category, and staff.
2. Open an `OPEN` or `ASSIGNED` request. Verify only active staff memberships with active accounts in that organization are selectable; residents and inactive staff are absent.
3. Assign or reassign a request and confirm in the dialog. Verify the success state, assignee, status, and assignment history; refresh and verify persistence. Try unassigning an `ASSIGNED` request; expect it to return to `OPEN`.
4. Try an inactive/cross-organization membership or request ID using a dedicated test account; expect backend rejection (`404` or `409`) and no successful-looking UI update.
5. As staff, verify only currently assigned requests appear. Open a job and check its status, priority, room/asset IDs, assignment, notes, and timeline.
6. On a dedicated test request, start work; hold with a reason; resume; add a note; then complete and confirm. Check each status/history entry and completion timestamp. Refresh before completion to verify persistence. Completed assignments are no longer available through the staff queue API after a full reload.
7. Attempt an invalid action from the current status; expect the backend to reject it, the UI to preserve the server state, and a useful error to appear. Test empty work queue, empty eligible-staff list, API errors/retry, and expired authentication.
8. Inspect Console and Network for React errors, failed requests, unexpected duplicate posts, incorrect payloads, CORS failures, or cross-organization data. Do not print credentials or bearer tokens.
9. Check 375px mobile, 768px tablet, 1280px desktop, and 1440px wide layouts for the queue, filters, detail history, forms, dialogs, keyboard focus, and horizontal overflow. The repository has no Playwright configuration; use browser responsive mode for this check.

## Phase 9: shared-space bookings and organization information

Phase 9 adds organization-scoped bookable spaces, resident booking requests, availability checks, manager review, booking status history, and a manager-editable building profile, contact directory, and structured information sections. Managers can persist their preferred dashboard widgets and resident-facing section order. Published organization information is visible to active organization members; managers can see and edit drafts. Residents can view and cancel only their own bookings. Staff can read published organization information but cannot manage bookings or edit content.

The new migration is `c582bd71f4a9_add_booking_and_organization_information.py`. Before using Phase 9 against an existing database, make a backup and apply the migration from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

The migration is additive. It creates profile, contact, information-section, dashboard-preference, and booking-status-history tables, adds review metadata and indexes to room bookings, and backfills an initial history snapshot for existing bookings. Do not point the smoke script or tests at the development database.

### Booking rules

- Booking times are entered as organization-local wall-clock values and stored as UTC. The organization timezone comes from its validated settings.
- Inputs must be unambiguous whole-minute local times. Offset-bearing values, past requests, daylight-saving gaps and ambiguous repeated times are rejected.
- Booking intervals are half-open: adjacent bookings are allowed, but overlapping `PENDING` or `CONFIRMED` requests are not. Rejected, cancelled, and completed bookings no longer block availability.
- A booking must fit the space capacity when a capacity is configured. Space changes never rewrite booking history.
- SQLite booking writes serialize with `BEGIN IMMEDIATE`; other supported databases lock the room row while checking and writing. Database constraints scope spaces, residents, reviewers, and status-history actors to the same organization.
- Managers need an active manager membership in the target organization. Platform-administrator status by itself does not grant manager access.

### Phase 9 API endpoints

All endpoints require authentication and are rooted at `/api/v1/organizations/{organization_id}`.

| Method and path | Access and behavior |
| --- | --- |
| `GET /{organization_id}/spaces` | Active organization members list active bookable spaces; managers may request `include_inactive=true`, search, filter by type, and paginate. |
| `POST /{organization_id}/spaces` | Organization manager creates a space. |
| `PATCH /{organization_id}/spaces/{room_id}` | Organization manager edits or deactivates a space. |
| `GET /{organization_id}/spaces/{room_id}/availability` | Active member checks `start_local` and `end_local` availability. |
| `POST /{organization_id}/spaces/{room_id}/bookings` | Resident requests a booking for themself. |
| `GET /{organization_id}/bookings` | Resident lists their own bookings; manager uses `manager=true` for the organization queue. Supports status, space, UTC range, and pagination filters. |
| `GET /{organization_id}/bookings/{booking_id}` | Resident reads their own booking; manager uses `manager=true` for organization bookings. |
| `POST /{organization_id}/bookings/{booking_id}/cancel` | Resident cancels their own eligible booking, with an optional reason. |
| `POST /{organization_id}/bookings/{booking_id}/confirm` | Manager confirms a pending request. |
| `POST /{organization_id}/bookings/{booking_id}/reject` | Manager rejects a pending request with a required reason. |
| `POST /{organization_id}/bookings/{booking_id}/manager-cancel` | Manager cancels an eligible booking with a required reason. |
| `POST /{organization_id}/bookings/{booking_id}/complete` | Manager marks a confirmed booking complete. |
| `GET /{organization_id}/information` | Active member reads published profile, contacts, sections, and resident section order. |
| `GET /{organization_id}/information/manage` | Manager reads drafts and all organization content. |
| `PATCH /{organization_id}/information/profile` | Manager updates and publishes/unpublishes the building profile. |
| `POST/PATCH /{organization_id}/information/contacts[/{contact_id}]` | Manager creates or edits contacts, publication, and archive state. |
| `POST/PATCH /{organization_id}/information/sections[/{section_id}]` | Manager creates or edits structured content, publication, and archive state. |
| `PATCH /{organization_id}/information/preferences` | Manager saves dashboard widget and resident section preferences. |

The public information view never returns unpublished or archived contacts and sections. Content is rendered as text; user-entered HTML is not executed. The endpoints do not provide AI, payments, maps, uploads, or notifications.

### Phase 9 verification on Windows

Run these commands from PowerShell:

```powershell
Set-Location D:\Capstone\frontend
npm test
npm run build

Set-Location D:\Capstone\backend
.\.venv\Scripts\python.exe -m pytest tests\test_bookings_information.py tests\test_migrations.py tests\test_models.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\booking_smoke.py
```

The booking smoke test migrates and uses a temporary SQLite file, creates disposable fake accounts, exercises real authenticated endpoints, and removes its data on exit. It does not modify `backend\harbour.db` and does not print credentials or bearer tokens.

### Phase 9 manual validation checklist

Use dedicated test accounts and fake data, never real resident contact details:

1. Start the API and frontend using the existing Phase 8 instructions. Sign in as an organization manager and create a bookable meeting/common space with a capacity; pause it and verify residents cannot book it while managers can still see it.
2. As a resident, browse spaces, check an available interval, request it, and verify it appears as pending. Try an overlapping request, a request above capacity, an offset-bearing time, and a daylight-saving gap/ambiguous time for a test organization with a matching timezone. Verify each invalid/conflicting request is rejected without a success state.
3. As a manager, confirm one pending request and reject another with a reason. Verify the status history, reviewer and reason. Confirm overlapping intervals are unavailable, adjacent intervals remain available, and cancelling/completing releases the interval as specified.
4. As the resident, verify only your own bookings appear and can be cancelled. Try another resident's booking and an ID from a different organization; verify access is denied and no data leaks.
5. As the manager, create a profile, contact, and facility/policy/resident-information/FAQ sections. Confirm drafts are manager-only, publish selected items, and verify residents and staff see only published, non-archived content. Check archive/unpublish behavior after refresh.
6. Save manager widget selections and resident section order; refresh and verify preferences persist for that organization. Switch organizations and confirm preferences and content remain separate.
7. Inspect keyboard navigation, focus visibility, form labels, error and empty states, reduced-motion behavior, and browser console/network activity. At 375px, 768px, 1280px, and 1440px, verify the booking queue, forms, information hub, dialogs, and no page-level horizontal overflow. No automated browser/responsive inspection is configured in this repository.
8. AI integration remains postponed. No AI feature is implemented in Phase 9; any future placeholder must be labeled “Coming Soon.”

### Phase 9 deferred scope and repository status

Payments, maps, uploads, notifications, AI integrations, multi-organization invitations, and Phase 10 remain out of scope. The supplied `D:\Capstone` directory is folder-backed and has no Git repository, so Git diff/status review is unavailable; compare files manually when needed.

## Start the frontend

Open a second terminal.

### Windows PowerShell

```powershell
cd D:\Capstone\frontend
npm install
npm run dev
```

### macOS / Linux

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The public landing page works without the API; sign-in, registration, and protected profile verification require the backend to be running and CORS to allow the frontend origin.

## Build the frontend

From the frontend directory:

```powershell
npm run build
```

```bash
npm run build
```

This runs strict TypeScript checking followed by the Vite production build.

## Environment settings

| Setting | Default | Purpose |
| --- | --- | --- |
| `APP_TITLE` | `Harbour API` | FastAPI/OpenAPI title |
| `APP_VERSION` | `0.1.0` | FastAPI/OpenAPI version |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated local browser origins allowed by CORS |
| `DATABASE_URL` | SQLite file under `backend/` | SQLAlchemy database URL; do not point tests at the development database |
| `JWT_SECRET_KEY` | unset (required for token issuance) | Random signing key with at least 32 bytes; never commit |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Access token lifetime, 1-1440 minutes |
| `ADMIN_EMAIL` | unset | Email for explicit administrator bootstrap command |
| `ADMIN_PASSWORD` | unset | 12-128 character bootstrap credential; never commit |
| `STORAGE_DIR` | `../storage` from the backend root | Private local files; relative paths resolve from `backend/` |
| `MAX_UPLOAD_FILE_BYTES` | `10485760` | Per-file upload limit, 1 byte–100 MiB |
| `MAX_ATTACHMENTS_PER_REQUEST` | `10` | Maximum attachments linked to one maintenance request |
| `PUBLIC_APP_BASE_URL` | `http://127.0.0.1:5173` | Absolute frontend URL embedded in generated QR images; HTTP(S) only |
| `FRONTEND_URL` | `http://localhost:5173` | Frontend URL for constructing password reset links (defaults to `PUBLIC_APP_BASE_URL`) |
| `RESEND_API_KEY` | unset | Resend API key for sending transactional password reset emails |
| `EMAIL_FROM` | `Harbour <onboarding@resend.dev>` | Sender address for outgoing transactional emails |

`backend/.env.example` is the template copied to `backend/.env`. The root `.env.example` is a reference copy. Real `.env` files, virtual environments, build output, and generated uploads are ignored by `.gitignore`.

The backend pins `tzdata` because Windows does not provide the IANA timezone database through `zoneinfo` by default; this enables consistent organization timezone validation across supported operating systems.

## Troubleshooting

- **Port 8000 is already in use:** stop the other service or select another Uvicorn port; keep the API URL consistent.
- **Port 5173 is already in use:** Vite is configured with `strictPort`, so it exits instead of silently changing ports. Stop the process using 5173 or update `frontend/vite.config.ts` and `FRONTEND_ORIGINS` together.
- **Browser CORS error:** set `FRONTEND_ORIGINS` in `backend/.env` to the exact origin shown in the browser address bar, then restart Uvicorn.
- **`uvicorn` or `pytest` not found:** activate `backend/.venv` or use its Python executable directly.
- **Migration fails:** confirm the backend virtual environment is active, the `DATABASE_URL` points to the intended SQLite file, and the file is writable. Inspect `python -m alembic current`; do not delete/recreate the database to recover.
- **Packages fail to install:** verify Python/Node/npm versions and network/package-index access, then retry the install command. No external database or third-party API is needed.

## Git and generated files

The supplied `D:\Capstone` folder is currently not a Git repository, so `git status` reports that it is not inside a work tree. No Git repository was initialized and no commit was created. If this folder is later initialized as a repository, run `git status --short` and confirm `.env`, `.venv`, `node_modules`, `frontend/dist`, test caches, SQLite files, and generated files under `storage/` are absent. The tracked `.env.example` files and `storage/uploads/.gitkeep` are intentional.

## Dependency note

The backend pins SQLAlchemy, Alembic, PyJWT, and Argon2. Authentication tests use pytest, FastAPI's TestClient, and HTTPX against isolated temporary databases.

## Phase 11: private attachments and managed QR codes

Maintenance attachments are stored in `STORAGE_DIR` outside the frontend and are never mounted as public static files. Uploads accept JPEG, PNG, WebP, and PDF with server-side signature/extension checks; defaults are 10 MiB per file and 10 files per request. Identical file content cannot be attached twice to the same request, including by different members. Residents may upload only to their own open requests, staff only to currently assigned requests, and managers to accessible requests that are not completed or cancelled. Request visibility rules also apply when listing, previewing, or downloading files. PDFs always download as attachments. Files are not virus-scanned; use only trusted local environments until an appropriate scanning/deployment policy is configured.

Managers can generate one active QR code per active room or non-retired asset. QR images are generated locally and stored privately; manager-only image retrieval is authenticated. Only the SHA-256 hash of the opaque scan token is persisted. Resolution requires an active membership in the target organization, and a QR token does not grant access by itself. Revocation disables scans and removes the stored image. A resident scan can open the maintenance form with the scanned room or asset selected.

| Method | Path | Access and behavior |
| --- | --- | --- |
| `GET` | `/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}/attachments` | Members allowed to view the request; paginated metadata |
| `POST` | `/api/v1/organizations/{organization_id}/maintenance-requests/{request_id}/attachments` | Request-authorized resident, assigned staff, or manager; multipart field `file` |
| `GET` | `/api/v1/organizations/{organization_id}/files/{file_id}/content` | Same request visibility as above; inline mode only for images |
| `GET` | `/api/v1/organizations/{organization_id}/qr/resources` | Active manager; eligible rooms/assets |
| `GET` | `/api/v1/organizations/{organization_id}/qr-codes` | Active manager; managed QR records |
| `POST` | `/api/v1/organizations/{organization_id}/qr-codes` | Active manager; JSON `{ "target_type": "ROOM"|"ASSET", "target_id": 1 }` |
| `GET` | `/api/v1/organizations/{organization_id}/qr-codes/{qr_id}/image` | Active manager; private PNG |
| `POST` | `/api/v1/organizations/{organization_id}/qr-codes/{qr_id}/revoke` | Active manager; revokes scan token and removes image |
| `GET` | `/api/v1/qr-codes/resolve/{opaque_token}` | Authenticated active organization member; returns minimal target details |

### Phase 11 migration and verification

The Phase 11 migration is additive and preserves existing file and QR metadata. The application does not migrate automatically on startup. Back up the intended database before applying this migration; the following Windows commands are from `D:\Capstone\backend` and affect the configured local database:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use isolated temporary databases; migration tests verify a fresh upgrade, downgrade/re-upgrade, and preservation of pre-existing file/QR records. Frontend verification from `D:\Capstone\frontend`:

```powershell
npm test
npm run build
```

### Phase 11 manual validation checklist

1. After confirming a backup and applying the migration, sign in as a manager. Open **Room and asset QR codes**, generate a code for a room and an asset, download each PNG, and confirm the same resource cannot receive a second active code.
2. Scan a code while signed out. Sign in as an active resident in that organization; confirm Harbour displays the matching resource and opens a preselected maintenance request. Try a user from a different organization and confirm the resource remains unavailable.
3. Submit a resident maintenance request, attach a JPEG/PNG/WebP and a PDF, preview an image, and download both. Confirm identical file content is rejected even if uploaded under another filename.
4. Sign in as assigned staff and manager. Confirm each can see attachments only on requests already visible to that role, and only assigned staff can add evidence to assigned work. Confirm residents cannot read another resident’s request.
5. Try an unsupported extension, mismatched file signature, empty file, and file above the configured limit. Confirm each upload is rejected and no partial file or metadata is left behind. Confirm completed/cancelled requests cannot receive more uploads and PDFs remain download-only.
6. Revoke a QR code. Confirm its image is no longer available, scans no longer resolve, and the manager can generate a replacement. Switch organizations and confirm resource lists, files, and QR records remain tenant-scoped.
7. Check keyboard operation, focus, upload progress/error/empty states, screen-reader labels, image preview, and narrow layouts at 375px, 768px, and desktop width. No external file or QR service is used.

## Phase 12: resident and staff maintenance history

Residents can search and filter their own requests by active, completed, and cancelled status, browse the server-paginated results, inspect a chronological timeline of status changes, assignments, and work notes, and cancel an open or assigned request after confirmation. The resident dashboard displays server-derived completion counts and completion timestamps. Staff can switch between active assignments and historical completed/cancelled assignments; historical request details are read-only. Staff history can be narrowed by completion status, text, room/asset ID, and completion date range. The API remains responsible for enforcing resident ownership, active staff assignments, and matching historical assignments. Timelines display names and notes as returned by the role-filtered detail API.

The existing list endpoint accepts `status_group=active|completed|cancelled`, `assignment_scope=active|history`, `search`, `room_id`, `asset_id`, timezone-aware `completed_from`/`completed_to`, and `sort=updated_desc`, in addition to the existing status, priority, category, and pagination parameters. `status` and `status_group` are mutually exclusive; completion date bounds require `assignment_scope=history`. No Phase 12 database migration is required, and no migration was applied.

### Phase 12 verification

From `D:\Capstone\backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_maintenance.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app
```

From `D:\Capstone\frontend`:

```powershell
npm test
npm run build
```

### Phase 12 manual validation checklist

1. As a resident, create a request, search for it, switch among Active, Completed, and Cancelled, and page through results. Confirm the counts remain organization/account scoped.
2. Open a request and verify the timeline places its status changes, assignment history, and work notes in chronological order. Confirm the completion timestamp appears for completed work.
3. Cancel an open or assigned request and verify the inline confirmation, success state, refreshed list, and cancelled timeline event. Confirm cancellation is unavailable after work has started or the request is terminal.
4. As assigned staff, compare Active work with Completed history. Apply the status, search, room/asset, and completion date filters, then open an old assignment and verify no work-changing controls or note form are available.
5. Try resident requests owned by another user, a staff member’s active requests, and terminal requests outside that staff member’s assignment history. Confirm the API denies unauthorized access regardless of client filters.
6. Check timeline and filter keyboard operation, accessible labels, error and empty states, and narrow layouts at 375px, 768px, and desktop width.

## Phase 13: organization onboarding and membership management

Managers can invite people into their organization; invitees join through a private link at `/invite/<token>`.

**Delivery:** Harbour does not send email. Creating (or resending) an invitation returns the link once; the manager copies it and shares it. Links are never returned by list endpoints, and only a SHA-256 hash of the token is stored. Invitations expire after 7 days (`INVITATION_EXPIRE_DAYS`, 1–60).

**Upgrade the database (back up `backend\harbour.db` first):**

```powershell
cd backend
Copy-Item harbour.db harbour.db.bak
.\.venv\Scripts\python.exe -m alembic upgrade head
```

**API:** `POST/GET /organizations/{id}/invitations`, `POST .../invitations/{iid}/revoke|resend`, `GET /organizations/{id}/members/directory`, public `POST /invitations/validate`, `POST /invitations/accept-new`, and authenticated `POST /invitations/accept`. Existing member endpoints handle role change and deactivate/reactivate; those actions are now audited.

**Rules:** managers only (invites for Resident or Staff); one pending invitation per organization and email; existing members cannot be re-invited; a link works once, then returns 410 when used, revoked, or expired; the signed-in email must match the invited email.

**Limitations:** no email or in-app notification for invitations; “remove” is deactivate/reactivate so history is preserved; managers can still promote members to Manager through the existing role control (last-manager and self-change guards apply); manage-members UI is for the active organization only.

**Verify:**

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q
cd ..\frontend; npm test; npm run build
```

**Manual checklist:** as manager open Members and invitations and invite a new email; copy the link; open it in a private window and create the account; confirm the new member appears; invite an existing account's email and accept after sign-in; try the link again (expect “already used”); revoke a pending invite and open it (expect “withdrawn”); resend and confirm the old link stops working; deactivate and reactivate a member; confirm a resident cannot open `/app/members`.


## Phase 14 – Dashboards, conversations, information hub

**Migration (back up `harbour.db` first):**

```powershell
cd backend
Copy-Item harbour.db harbour.db.bak
.\.venv\Scripts\python.exe -m alembic upgrade head
```

**Run:** `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000` and, in `frontend`, `npm run dev`.

**Tests:** `cd backend; .\.venv\Scripts\python.exe -m pytest -q` then `cd ..\frontend; npm test; npm run build`.

**Manual checklist:** as manager open Dashboard & Experience, change the preset (preview, choose keep/merge/reset, confirm), reorder and rename sections, save draft, publish, and reset to preset; sign in as a resident and confirm the published layout, then customise and reset your own layout; as resident start a conversation under Messages; as manager see the unread badge, reply, resolve and reopen; confirm staff has no Messages link; add a custom field and contact with an audience and confirm a resident only sees what is visible to them; archive a field and confirm data is kept.

**Limitations:** presets are stored separately from `organization_type`; reordering uses Up/Down buttons rather than drag and drop; the migration downgrade fails if the new contact categories are in use; opening a conversation does not mark its notification read; information sections have backend audience support but no UI.


## Phase 15 – Platform admin console and four-role access

**Platform Admin is separate from Organization Admin.** A platform admin (`is_platform_admin`) manages the platform at `/app/platform`; it does not get organization-role routes (403 by design). Organization managers never see platform routes.

Sections: Home (real counts, warnings), Organizations, Users, Audit log, Settings, Operations. Suspend/reactivate (organizations and users) and membership role/status changes need a confirm dialog (`confirm:true` server side), never delete data, and are written to the append-only `platform_audit_logs` table (searchable; not claimed tamper-proof). There is no impersonation, password reset or billing. Platform settings (`registration_enabled`, `conversations_enabled`) are enforced by the API. Operations reports last-login, application errors and email delivery as "not captured".

### Role and visibility matrix
| | Platform Admin | Manager | Staff | Resident |
|---|---|---|---|---|
| Platform console | yes | no | no | no |
| Org routes | 403 | own org | own org | own org |
| Spaces list | no | all (incl. hidden) | all active, read-only | all active |
| Book a space | no | review requests | no | bookable spaces only |
| Maintenance | no | assign/manage | assigned work | own requests |

Space bug root cause: API-created spaces default to `is_bookable=false`, and residents were only shown spaces that were both active and bookable. Members now see all active spaces; bookability only gates booking.

### Apply
```powershell
cd backend
Copy-Item harbour.db harbour.db.bak
.\.venv\Scripts\python.exe -m alembic upgrade head   # head a2d9c4e61b83
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
cd ..\frontend; npm run dev
```
Tests: `python -m pytest -q` (backend), `npm test` and `npm run build` (frontend).

### Manual checklist
1. Admin: open Platform, search an organization, suspend it (confirm), verify its members get 403, reactivate; check the Audit log entries.
2. Admin: turn off registration, confirm `/register` is refused; turn it back on.
3. Manager: create a space (visible + bookable), confirm resident and staff can see it; resident can request a time, staff cannot.
4. Resident to manager to staff maintenance flow.

### Limitations
Last login, application errors and email delivery are not captured. The audit log is append-only by API design only.


## Phase 16 – Operations intelligence, analytics and reporting

Routes (all authorization is server-side): `GET /api/v1/platform/analytics` (platform admin), `GET /api/v1/organizations/{id}/analytics` + `/insights` + `/export/maintenance` (manager), `/analytics/staff` (staff, own assignments only), `/analytics/resident` + `/export/resident` (resident, own requests only). UI: `/app/analytics` (role-specific) and `/app/platform/analytics`.

Metric definitions (one implementation in `backend/app/services/analytics.py`):
- Date filters apply to request **creation date** (UTC); staff workload uses assignment date.
- Completion rate = COMPLETED / all requests created in the period.
- Resolution time = `completed_at - created_at`, only completed requests with both timestamps and a non-negative duration.
- Backlog = requests created in the period still OPEN, ASSIGNED, IN_PROGRESS or ON_HOLD.
- Period comparison = the immediately preceding window of equal length; percentage is omitted when the baseline is zero.
- Insights (deterministic, no AI): growing backlog (>10% vs previous period, baseline > 0), deteriorating resolution (>15%, at least 3 completed in each period), recurring category (>=40% share, >=5 total), workload imbalance (one staff >=3 active while another has 0), unresolved high/urgent (>=2).

Not available because the data does not exist: overdue requests (no due date), reopened rate (no reopen event), booking utilisation/occupancy reporting, building filter. These are omitted rather than estimated.

CSV exports apply the same filters as the report, are capped at 5,000 rows, escape commas/quotes/newlines and prefix formula-leading cells (`= + - @`) with an apostrophe. Invalid presets, ranges, statuses and priorities return 422.

Tests: `cd backend; .\.venv\Scripts\python.exe -m pytest tests\test_phase16.py -q` and `cd frontend; npm test`.


## Phase 17 – Production Readiness, Security Hardening, Deployment & Reliability

Phase 17 represents the final planned phase of Harbour, hardening the application for production deployment, closing authentication and session risks, introducing rate limiting, automated backup/restore SOPs, and providing operational observability.

### Core Enhancements:
1. **Password Recovery Workflow**:
   - `POST /api/v1/auth/forgot-password` generates a cryptographically secure, single-use, 32-byte token hashed with SHA-256 and stored in the new `password_reset_tokens` table.
   - 30-minute expiry window. Generic response prevents email enumeration attacks.
   - `POST /api/v1/auth/reset-password` verifies token hash, enforces password length (>= 12 chars), updates Argon2 password hash, invalidates the token, and revokes all previous active sessions.
   - Frontend UI: `/forgot-password` and `/reset-password` pages with full error handling and redirects.
2. **Session Invalidation & Revocation**:
   - Added `User.token_version: int`.
   - Access tokens encode user's active version claim (`"v"`).
   - Calling `POST /api/v1/auth/logout` increments `token_version`, immediately invalidating all outstanding tokens across all instances without requiring external distributed session caches.
   - Account suspension (`is_active=False`) continues to be strictly enforced on every protected request.
3. **Sliding-Window Rate Limiting**:
   - Implemented thread-safe sliding-window rate limiter in `app/core/rate_limit.py`.
   - Attached to sensitive endpoints: `/register`, `/login`, `/forgot-password`, `/reset-password`.
   - Returns HTTP 429 with standard `Retry-After` header when thresholds are exceeded.
   - Inspects `X-Forwarded-For` only when requests originate from configured `TRUSTED_PROXIES` to prevent IP spoofing.
4. **Health Probes & Security Headers**:
   - Liveness probe: `GET /api/v1/health` (HTTP 200 `{"status": "ok", "service": "harbour-api"}`).
   - Readiness probe: `GET /api/v1/ready` (actively verifies database connectivity `SELECT 1` and storage directory accessibility; returns 503 if unavailable).
   - Security middleware injects `X-Request-ID` tracing, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.
5. **Fail-Fast Production Configuration Validation**:
   - Startup validation refuses to boot when `ENVIRONMENT=production` if `JWT_SECRET_KEY` is too short (< 32 bytes) or uses placeholder values, or if `FRONTEND_ORIGINS` contains wildcards or localhost origins.
6. **Automated Backup & Restoration Tooling**:
   - `backend/scripts/backup.py`: Creates timestamped `.tar.gz` archive containing SQLite snapshot (or pg_dump), uploaded `storage/` directory, `manifest.json`, and SHA-256 checksum file; automatic retention pruning.
   - `backend/scripts/restore.py`: Tar-slip path traversal protection, SHA-256 verification, isolated staging extraction, and `--verify-only` integrity check mode.
7. **Deployment Artifacts**:
   - Multi-stage production `Dockerfile` with non-root security (`harbour` user).
   - `docker-compose.yml` for unified local/production container execution.
   - `.env.production.example` template with comprehensive configuration documentation.
   - Standalone guides: `DEPLOYMENT.md` and `BACKUP_RESTORE.md`.

### Verification Commands:
- Backend test suite (249 tests):
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m pytest -q
  ```
- Frontend test suite (69 tests):
  ```powershell
  cd frontend
  npm test
  ```
- Frontend production build:
  ```powershell
  cd frontend
  npm run build
  ```
- Backup and verification drill:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe scripts/backup.py --destination ../backups --retention 7
  .\.venv\Scripts\python.exe scripts/restore.py ../backups/<backup_file>.tar.gz --verify-only
  ```

## Licence

© 2026 Sourav. All rights reserved; see [LICENSE](LICENSE). You may read the code and run it to evaluate it, but
not reuse it without permission.
