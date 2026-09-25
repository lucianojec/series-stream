from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.episode import Episode
from app.models.series import Series
from app.models.user import User, UserRole


def _make_user(db: Session) -> None:
    db.add(
        User(
            username="admin",
            password_hash=hash_password("secret123"),
            role=UserRole.ADMIN,
            active=True,
        )
    )
    db.commit()


def _auth_header(client: TestClient) -> dict[str, str]:
    token = client.post(
        "/api/auth/login", data={"username": "admin", "password": "secret123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_episode(db: Session) -> None:
    series = Series(name="Demo", slug="demo", enabled=True, weight=1)
    db.add(series)
    db.flush()
    db.add(
        Episode(
            series_id=series.id,
            season_number=1,
            episode_number=1,
            title="Pilot",
            file_path="demo/season_01/S01E01.mp4",
            duration_seconds=3600.0,
            enabled=True,
        )
    )
    db.commit()


def test_channel_now_requires_auth(client: TestClient) -> None:
    assert client.get("/api/channel/now").status_code == 401


def test_channel_now_returns_current_program(client: TestClient, db_session: Session) -> None:
    _make_user(db_session)
    _make_episode(db_session)

    response = client.get("/api/channel/now", headers=_auth_header(client))

    assert response.status_code == 200
    body = response.json()
    assert body["series"] == "Demo"
    assert body["season"] == 1
    assert body["episode"] == 1
    assert body["title"] == "Pilot"
    assert body["video_url"] == "/media/demo/season_01/S01E01.mp4"
    assert body["offset_seconds"] >= 0
    assert body["duration_seconds"] == 3600.0
    assert body["started_at"] and body["ends_at"]


def test_channel_now_404_when_no_programming(client: TestClient, db_session: Session) -> None:
    _make_user(db_session)

    response = client.get("/api/channel/now", headers=_auth_header(client))

    assert response.status_code == 404
