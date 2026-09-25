#!/usr/bin/env bash
set -euo pipefail

MEDIA=media/_demo/season_01
mkdir -p "$MEDIA"

echo "--- generate 2 sample mp4s in the backend container and copy to host media:"
for ep in S01E01 S01E02; do
  docker compose exec -T backend sh -lc "ffmpeg -y -f lavfi -i testsrc=duration=3:size=320x240:rate=10 -f lavfi -i sine=frequency=1000:duration=3 -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest /tmp/$ep.mp4 >/tmp/ff.log 2>&1; echo generated-$ep"
  docker compose exec -T backend cat "/tmp/$ep.mp4" > "$MEDIA/$ep.mp4"
done
ls -l "$MEDIA"

echo "--- run library scanner:"
docker compose exec -T backend python -m app.services.library_scanner

echo "--- login + GET /api/channel/now:"
TOKEN=$(curl -s -X POST http://localhost:8080/api/auth/login -d username=admin -d password=admin_dev | grep -oP '(?<="access_token":")[^"]+')
NOW=$(curl -s http://localhost:8080/api/channel/now -H "Authorization: Bearer $TOKEN")
echo "$NOW"
VURL=$(printf '%s' "$NOW" | grep -oP '(?<="video_url":")[^"]+')
echo "--- video_url = $VURL"

echo "--- Range request through nginx (expect HTTP 206 + Content-Range):"
curl -s -o /dev/null -D - -H "Range: bytes=0-99" "http://localhost:8080$VURL" | head -n 12

echo "--- cleanup: remove demo media + demo library rows:"
rm -rf media/_demo
docker compose exec -T backend python - <<'PY'
from sqlalchemy import select
from app.core.database import SessionLocal
from app.models.schedule import ScheduleItem
from app.models.series import Series

db = SessionLocal()
db.query(ScheduleItem).delete()
demo = db.scalar(select(Series).where(Series.slug == "_demo"))
if demo:
    db.delete(demo)
db.commit()
print("cleanup done")
PY
