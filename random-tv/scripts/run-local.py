#!/usr/bin/env python3
"""Run random-tv on a single port without Docker.

Stands in for the nginx + frontend containers of docker-compose.yml:
  /api/    -> the FastAPI app (backend/app)
  /media/  -> the video library, with HTTP Range support
  /        -> the built SPA (frontend/dist), falling back to index.html

Usage (from anywhere):  .venv/bin/python scripts/run-local.py
Requires: `pip install -r requirements.txt` and `npm run build` in frontend/.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
DIST = ROOT / "frontend" / "dist"


def load_env(path: Path) -> None:
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def add_ffprobe_to_path() -> None:
    # Optional: use the static ffprobe from the `static-ffmpeg` package when
    # the system has none (the Docker image installs ffmpeg via apt instead).
    try:
        from static_ffmpeg import run
    except ImportError:
        return
    _, ffprobe = run.get_or_fetch_platform_executables_else_raise()
    os.environ["PATH"] = f"{Path(ffprobe).parent}{os.pathsep}{os.environ['PATH']}"


def main() -> None:
    load_env(ROOT / ".env")
    add_ffprobe_to_path()
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))

    import uvicorn
    from alembic import command
    from alembic.config import Config
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from app.core.config import settings
    from app.main import app
    from app.seed import seed_admin, seed_schedules

    # Same steps as backend/entrypoint.sh.
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    seed_admin()
    seed_schedules()

    app.mount(settings.media_url_prefix, StaticFiles(directory=settings.media_root), name="media")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        candidate = (DIST / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(DIST):
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("HTTP_PORT", "8080")))


if __name__ == "__main__":
    main()
