#!/bin/sh
# Container start-up: migrate the database, optionally fill it with the demo, run the app.
set -e
cd /app/backend

# Render tells us the public address; use it so no manual URL settings are needed.
if [ -n "$RENDER_EXTERNAL_URL" ]; then
  export FRONTEND_ORIGINS="${FRONTEND_ORIGINS:-$RENDER_EXTERNAL_URL}"
  export PUBLIC_APP_BASE_URL="${PUBLIC_APP_BASE_URL:-$RENDER_EXTERNAL_URL}"
fi

alembic upgrade head

# Demo data (Green Valley). Only runs when SEED_DEMO=true and the database has no users yet.
if [ "$SEED_DEMO" = "true" ]; then
  EMPTY=$(python - <<'PY'
from sqlalchemy import func, select
from app.db.session import SessionLocal
from app.db.models import User
with SessionLocal() as db:
    print("yes" if (db.scalar(select(func.count()).select_from(User)) or 0) == 0 else "no")
PY
)
  if [ "$EMPTY" = "yes" ]; then
    python scripts/seed_green_valley.py || echo "Demo seed failed; the app will still start."
  fi
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --proxy-headers --forwarded-allow-ips "*"
