# syntax=docker/dockerfile:1.4
# ==============================================================================
# HARBOUR MULTI-STAGE PRODUCTION DOCKERFILE
# ==============================================================================

# ------------------------------------------------------------------------------
# Stage 1: Frontend Build
# ------------------------------------------------------------------------------
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ------------------------------------------------------------------------------
# Stage 2: Production Backend Runner
# ------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runner

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    FRONTEND_DIST_DIR=/app/frontend/dist

# Install runtime dependencies and security utilities
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Create a dedicated unprivileged system user and group
RUN groupadd -r -g 10001 harbour && \
    useradd -r -u 10001 -g harbour -m -s /sbin/nologin -c "Harbour App User" harbour

WORKDIR /app

# Install Python dependencies
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy backend application source
COPY --chown=harbour:harbour backend /app/backend

# Copy compiled frontend distribution from Stage 1
COPY --from=frontend-builder --chown=harbour:harbour /app/frontend/dist /app/frontend/dist

COPY --chown=harbour:harbour start.sh /app/start.sh

# Create persistent storage directories with appropriate permissions
RUN mkdir -p /app/storage /app/backups && \
    chown -R harbour:harbour /app/storage /app/backups /app

# Switch to unprivileged non-root user
USER harbour

EXPOSE 8000

# Health check probe against the Phase 17 health endpoint
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://127.0.0.1:8000/api/v1/health || exit 1

# Production server entrypoint: migrate, optional demo data, then run (see start.sh)
CMD ["sh", "/app/start.sh"]
