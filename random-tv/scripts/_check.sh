#!/usr/bin/env bash
set -euo pipefail

echo "--- demo media still present?"
ls -l media/_demo/season_01 2>/dev/null || echo "media/_demo removido"

echo "--- row counts:"
docker compose exec -T backend python - <<'PY'
from sqlalchemy import func, select
from app.core.database import SessionLocal
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.models.episode import Episode

db = SessionLocal()
print("series        =", db.scalar(select(func.count()).select_from(Series)))
print("episodes      =", db.scalar(select(func.count()).select_from(Episode)))
print("schedule_items=", db.scalar(select(func.count()).select_from(ScheduleItem)))
PY
