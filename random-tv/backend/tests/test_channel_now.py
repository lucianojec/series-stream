from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes import admin as admin_routes
from app.api.routes import channel as channel_routes
from app.core.config import settings
from app.core.security import hash_password
from app.models.episode import Episode
from app.models.series import CONTENT_DOCUMENTARY, Series
from app.models.user import User, UserRole

FIXED_NOW = datetime(2026, 1, 1, 20, 0, 0)


@pytest.fixture
def headers(client: TestClient, db_session: Session) -> dict[str, str]:
    db_session.add(
        User(
            username="viewer",
            password_hash=hash_password("secret123"),
            role=UserRole.VIEWER,
            active=True,
        )
    )
    db_session.commit()
    return _login(client, "viewer")


def _login(client: TestClient, username: str) -> dict[str, str]:
    token = client.post(
        "/api/auth/login", data={"username": username, "password": "secret123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch):
    """Control the server's clock in the routes."""

    class Clock:
        now = FIXED_NOW

        def advance(self, **kwargs: float) -> None:
            self.now += timedelta(**kwargs)

    instance = Clock()
    monkeypatch.setattr(channel_routes, "utcnow", lambda: instance.now)
    monkeypatch.setattr(admin_routes, "utcnow", lambda: instance.now)
    return instance


def _make_channel(db: Session, slug: str = "demo", episodes: int = 1, **fields) -> Series:
    series = Series(name=slug.title(), slug=slug, **fields)
    db.add(series)
    db.flush()
    for number in range(1, episodes + 1):
        db.add(
            Episode(
                series_id=series.id,
                season_number=1,
                episode_number=number,
                title="Pilot" if number == 1 else f"Episode {number}",
                file_path=f"{slug}/season_01/S01E{number:02d}.mp4",
                duration_seconds=3600.0,
            )
        )
    db.commit()
    return series


def test_channels_require_auth(client: TestClient, db_session: Session) -> None:
    series = _make_channel(db_session)

    assert client.get("/api/channels").status_code == 401
    assert client.get(f"/api/channels/{series.id}/now").status_code == 401


def test_now_returns_current_program(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    series = _make_channel(db_session)

    response = client.get(f"/api/channels/{series.id}/now", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["channel_id"] == series.id
    assert body["channel_name"] == "Demo"
    assert body["content_type"] == "series"
    assert body["series"] == "Demo"
    assert body["season"] == 1
    assert body["episode"] == 1
    assert body["title"] == "Pilot"
    assert body["video_url"] == "/media/demo/season_01/S01E01.mp4"
    assert body["offset_seconds"] >= 0
    assert body["duration_seconds"] == 3600.0
    assert body["started_at"] and body["ends_at"]


def test_now_follows_the_clock_for_everyone(
    client: TestClient, db_session: Session, headers: dict[str, str], clock
) -> None:
    series = _make_channel(db_session, episodes=10)
    url = f"/api/channels/{series.id}/now"
    db_session.add(
        User(username="other", password_hash=hash_password("secret123"), role=UserRole.VIEWER)
    )
    db_session.commit()
    other = _login(client, "other")

    first = client.get(url, headers=headers).json()
    assert first["offset_seconds"] == 0
    assert first["started_at"] == FIXED_NOW.isoformat()

    clock.advance(minutes=25)
    body = client.get(url, headers=headers).json()
    assert body["episode_id"] == first["episode_id"]
    assert body["offset_seconds"] == 25 * 60
    assert client.get(url, headers=other).json() == body

    # Nobody asks anything for three hours.
    clock.advance(hours=3)
    body = client.get(url, headers=other).json()
    assert body["episode"] == (first["episode"] - 1 + 3) % 10 + 1
    assert body["offset_seconds"] == 25 * 60
    assert client.get(url, headers=headers).json() == body


def test_skip_only_affects_the_selected_channel(
    client: TestClient, db_session: Session, headers: dict[str, str], clock
) -> None:
    a = _make_channel(db_session, "aaa", episodes=5)
    b = _make_channel(db_session, "bbb", episodes=5)
    db_session.add(
        User(username="admin", password_hash=hash_password("secret123"), role=UserRole.ADMIN)
    )
    db_session.commit()
    admin = _login(client, "admin")
    before = {s.id: client.get(f"/api/channels/{s.id}/now", headers=headers).json() for s in (a, b)}
    clock.advance(minutes=10)

    assert client.post(f"/api/admin/channels/{a.id}/skip", headers=headers).status_code == 403
    skipped = client.post(f"/api/admin/channels/{a.id}/skip", headers=admin).json()

    now_a = client.get(f"/api/channels/{a.id}/now", headers=headers).json()
    now_b = client.get(f"/api/channels/{b.id}/now", headers=headers).json()
    assert now_a == skipped
    assert now_a["episode_id"] != before[a.id]["episode_id"]
    assert now_a["offset_seconds"] == 0
    assert now_b["episode_id"] == before[b.id]["episode_id"]
    assert now_b["offset_seconds"] == 600


def test_list_shows_only_enabled_channels_with_playable_videos(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    good = _make_channel(db_session, "good", episodes=3)
    docs = _make_channel(db_session, "docs", episodes=2, content_type=CONTENT_DOCUMENTARY)
    _make_channel(db_session, "off", episodes=3, enabled=False)
    _make_channel(db_session, "empty", episodes=0)
    gone = _make_channel(db_session, "gone", episodes=1)
    gone.episodes[0].available = False
    good.episodes[0].enabled = False
    db_session.commit()

    body = client.get("/api/channels", headers=headers).json()

    assert [(c["id"], c["content_type"], c["episode_count"]) for c in body] == [
        (docs.id, "documentary", 2),
        (good.id, "series", 2),
    ]
    assert all(c["current_title"] for c in body)
    # No path of the server is exposed to viewers.
    assert not any("path" in key for c in body for key in c)


def test_unknown_disabled_and_empty_channels(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    off = _make_channel(db_session, "off", enabled=False)
    empty = _make_channel(db_session, "empty", episodes=0)

    unknown = client.get("/api/channels/999/now", headers=headers)
    disabled = client.get(f"/api/channels/{off.id}/now", headers=headers)
    no_video = client.get(f"/api/channels/{empty.id}/now", headers=headers)

    assert (unknown.status_code, unknown.json()["detail"]) == (404, "Canal não encontrado.")
    assert disabled.status_code == 409
    assert "desabilitado" in disabled.json()["detail"]
    assert no_video.status_code == 404
    assert no_video.json()["detail"] == "Nenhum vídeo disponível no momento."


def test_disabled_channel_keeps_running(
    client: TestClient, db_session: Session, headers: dict[str, str], clock
) -> None:
    series = _make_channel(db_session, episodes=10)
    url = f"/api/channels/{series.id}/now"
    first = client.get(url, headers=headers).json()
    series.enabled = False
    db_session.commit()
    clock.advance(hours=2, minutes=5)
    assert client.get(url, headers=headers).status_code == 409
    series.enabled = True
    db_session.commit()

    body = client.get(url, headers=headers).json()

    assert body["episode"] == (first["episode"] - 1 + 2) % 10 + 1
    assert body["offset_seconds"] == 300


def test_vanished_files_never_reach_the_player(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    series = _make_channel(db_session, episodes=2)
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    folder = tmp_path / "demo" / "season_01"
    folder.mkdir(parents=True)
    for number in (1, 2):
        (folder / f"S01E{number:02d}.mp4").write_bytes(b"\x00")
    url = f"/api/channels/{series.id}/now"
    first = client.get(url, headers=headers).json()

    (tmp_path / first["video_url"].removeprefix("/media/")).unlink()
    second = client.get(url, headers=headers).json()
    assert second["episode_id"] != first["episode_id"]

    (tmp_path / second["video_url"].removeprefix("/media/")).unlink()
    response = client.get(url, headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Nenhum vídeo disponível no momento."
    assert client.get("/api/channels", headers=headers).json() == []
    assert series.enabled is True
    assert len(series.episodes) == 2


def test_old_global_endpoint_is_gone(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/channel/now").status_code == 401
    response = client.get("/api/channel/now", headers=headers)
    assert response.status_code == 410
    assert "Atualize" in response.json()["detail"]
