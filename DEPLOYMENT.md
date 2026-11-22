# Harbour Production Deployment & Operations Guide

This guide describes how to deploy, configure, secure, and operate **Harbour** in a production environment.

---

## 1. Architecture Overview

Harbour consists of:
- **Backend API**: FastAPI (Python 3.12+), SQLAlchemy 2.0 ORM, Alembic migrations, Uvicorn ASGI server.
- **Frontend SPA**: React 19, TypeScript, Vite. Compiled to static HTML/CSS/JS.
- **Database**:
  - Small to medium single-node deployments: SQLite in WAL mode on persistent NVMe volume.
  - Multi-instance / clustered deployments: PostgreSQL 15+ (`postgresql+psycopg2`).
- **File Storage**: Local persistent filesystem volume under `/app/storage` (organized into subfolders for attachments, documents, and QR exports).
- **Security & Reliability**:
  - Sliding-window IP rate limiting with trusted proxy header extraction.
  - User session invalidation via `token_version` claim.
  - SHA-256 hashed single-use password recovery tokens.
  - Liveness (`/api/v1/health`) and readiness (`/api/v1/ready`) probes.
  - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`) and `X-Request-ID` tracing.

---

## 2. Environment Configuration

Copy `.env.production.example` to `.env` in the deployment directory:

```bash
cp .env.production.example .env
chmod 600 .env
```

### Critical Production Rules:
1. **`ENVIRONMENT=production`**:
   Enforces runtime validation during startup. If `JWT_SECRET_KEY` is shorter than 32 bytes or uses a known placeholder, or if `FRONTEND_ORIGINS` contains `*` or localhost, the server **fails fast** and refuses to start.
2. **`JWT_SECRET_KEY`**:
   Generate a cryptographically secure 64-character secret:
   ```bash
   openssl rand -hex 32
   ```
3. **`FRONTEND_ORIGINS`**:
   Must match the exact HTTPS domain of your production app (e.g., `https://harbour.yourdomain.com`).
4. **`PUBLIC_APP_BASE_URL` & `FRONTEND_URL`**:
   Must match the root domain (e.g., `https://harbour.yourdomain.com`). This origin is used to construct single-use password reset URLs (`/reset-password?token=...`) and organization invitations.
5. **`RESEND_API_KEY` & `EMAIL_FROM` (Transactional Email)**:
   Harbour uses Resend as its preferred transactional email provider.
   - Create an API key in your [Resend](https://resend.com) dashboard (`re_...`).
   - Configure `EMAIL_FROM=Harbour <notifications@yourdomain.com>` matching your verified domain in Resend.
   - If Resend is not configured, Harbour supports standard SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`).
   - In local development mode without configured credentials, reset links are safely logged to console output.
6. **`TRUSTED_PROXIES`**:
   Configure the IP address or CIDR range of your reverse proxy (e.g., `127.0.0.1`, `10.0.0.0/8`). Client-supplied `X-Forwarded-For` headers are only inspected when requests originate from these trusted IPs.

---

## 3. Database Initialization & Migrations

Harbour uses Alembic for safe, additive database migrations.

### Applying Migrations
Run migrations before launching or restarting the backend process:

```bash
cd backend
alembic upgrade head
```

### Initial Platform Administrator Setup
To bootstrap the initial platform administrator securely on first launch, set the following environment variables:

```ini
ADMIN_EMAIL=admin@yourdomain.com
ADMIN_PASSWORD=YourStrongPasswordHere123!
```

Upon application startup, Harbour checks if this account exists. If not, it creates it with `is_platform_admin=True`. Once created, remove `ADMIN_PASSWORD` from `.env` to follow least-privilege principles.

---

## 4. Production Deployment Options

### Option A: Docker / Container Deployment (Recommended)

1. **Build and start containers:**
   ```bash
   docker compose up -d --build
   ```
2. **Apply migrations:**
   ```bash
   docker compose exec harbour alembic -c /app/backend/alembic.ini upgrade head
   ```
3. **Check container status:**
   ```bash
   docker compose ps
   docker compose logs -f harbour
   ```

### Option B: Systemd Direct Host Deployment

1. **Build Frontend:**
   ```bash
   cd frontend
   npm ci
   npm run build
   ```
2. **Set up Python Virtual Environment:**
   ```bash
   cd ../backend
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --upgrade pip
   pip install -r requirements.txt
   alembic upgrade head
   ```
3. **Systemd Service Unit (`/etc/systemd/system/harbour.service`):**
   ```ini
   [Unit]
   Description=Harbour Property Management API
   After=network.target

   [Service]
   Type=simple
   User=harbour
   Group=harbour
   WorkingDirectory=/opt/harbour/backend
   EnvironmentFile=/opt/harbour/.env
   ExecStart=/opt/harbour/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4 --proxy-headers
   Restart=always
   RestartSec=5s

   # Sandboxing & Hardening
   ProtectSystem=full
   ProtectHome=true
   NoNewPrivileges=true
   PrivateTmp=true

   [Install]
   WantedBy=multi-user.target
   ```
4. **Enable and start service:**
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now harbour
   ```

---

## 5. Reverse Proxy Configuration

### Nginx Configuration Template (`/etc/nginx/sites-available/harbour.conf`)

```nginx
server {
    listen 80;
    server_name harbour.yourdomain.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name harbour.yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/harbour.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/harbour.yourdomain.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    # HSTS & Security Headers
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;

    client_max_body_size 12M;

    # Static Frontend Assets
    location / {
        root /opt/harbour/frontend/dist;
        try_files $uri $uri/ /index.html;
        expires 1h;
        add_header Cache-Control "public, no-transform";
    }

    # Backend API & WebSocket Reverse Proxy
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 10s;
        proxy_read_timeout 60s;
    }
}
```

---

## 6. Health & Observability

Harbour provides two standardized HTTP probe endpoints:

1. **Liveness Check (`GET /api/v1/health`):**
   - Returns HTTP 200 `{"status": "ok", "service": "harbour-api", "version": "0.1.0"}`.
   - Use for container liveness and load balancer health checks.
2. **Readiness Check (`GET /api/v1/ready`):**
   - Actively verifies database connectivity (`SELECT 1`) and storage directory writability.
   - Returns HTTP 200 if dependencies are operational:
     ```json
     {"status": "ready", "checks": {"database": "connected", "storage": "available"}}
     ```
   - Returns HTTP 503 if any dependency is degraded, preventing broken instances from receiving user traffic.
3. **Structured Request Tracing:**
   - Every request is tagged with an `X-Request-ID` UUID (or propagates incoming client request ID).
   - Unhandled exceptions log the request ID and return safe, sanitized error responses to clients without leaking stack traces.

---

## 7. Operational Runbook & Verification Checklist

Before opening user traffic:
1. Verify migrations are applied: `alembic current` matches `alembic heads`.
2. Verify probe responses:
   ```bash
   curl -i http://127.0.0.1:8000/api/v1/health
   curl -i http://127.0.0.1:8000/api/v1/ready
   ```
3. Verify TLS certificate and HTTPS redirection.
4. Verify non-root execution (`ps aux | grep uvicorn` runs as `harbour`).
5. Run the backup dry-run test: `python scripts/backup.py --retention 7`.
