from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.models.user import User, UserRole


def _make_admin(db: Session) -> None:
    db.add(
        User(
            username="admin",
            password_hash=hash_password("secret123"),
            role=UserRole.ADMIN,
            active=True,
        )
    )
    db.commit()


def _make_viewer(db: Session) -> None:
    db.add(
        User(
            username="viewer",
            password_hash=hash_password("secret123"),
            role=UserRole.VIEWER,
            active=True,
        )
    )
    db.commit()


def _token(client: TestClient, username: str, password: str = "secret123") -> dict[str, str]:
    token = client.post(
        "/api/auth/login", data={"username": username, "password": password}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_library(db: Session) -> Series:
    series = Series(name="Friends", slug="friends", enabled=True, weight=1)
    db.add(series)
    db.flush()
    for n in range(1, 4):
        db.add(
            Episode(
                series_id=series.id,
                season_number=1,
                episode_number=n,
                title=f"S01E{n:02d}",
                file_path=f"friends/season_01/S01E{n:02d}.mp4",
                duration_seconds=1800.0,
                enabled=True,
            )
        )
    db.commit()
    return series


def test_admin_requires_admin_role(client: TestClient, db_session: Session) -> None:
    _make_viewer(db_session)
    headers = _token(client, "viewer")
    assert client.get("/api/admin/dashboard", headers=headers).status_code == 403


def test_admin_requires_auth(client: TestClient) -> None:
    assert client.get("/api/admin/dashboard").status_code == 401


def test_dashboard_reports_counts(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    _make_library(db_session)
    headers = _token(client, "admin")

    body = client.get("/api/admin/dashboard", headers=headers).json()

    assert body["series_count"] == 1
    assert body["episode_count"] == 3
    assert body["library_hours"] == 1.5  # 3 * 1800s
    (channel,) = body["channels"]
    assert channel["name"] == "Friends"
    assert channel["enabled"] is True
    assert channel["available_count"] == 3
    assert channel["current"] is not None
    assert channel["next"] is not None


def test_series_toggle_and_weight(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    series = _make_library(db_session)
    headers = _token(client, "admin")

    response = client.patch(
        f"/api/admin/series/{series.id}",
        headers=headers,
        json={"enabled": False, "weight": 5},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["weight"] == 5


def test_skip_recomputes_schedule(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    series = _make_library(db_session)
    headers = _token(client, "admin")

    before = client.get(f"/api/channels/{series.id}/now", headers=headers).json()
    skipped = client.post(f"/api/admin/channels/{series.id}/skip", headers=headers)

    assert skipped.status_code == 200
    body = skipped.json()
    # The skipped episode should not be the one now on air.
    assert body["episode_id"] != before["episode_id"]


def test_create_and_list_users(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    headers = _token(client, "admin")

    created = client.post(
        "/api/admin/users",
        headers=headers,
        json={"username": "bob", "password": "pw12345", "role": "VIEWER"},
    )
    assert created.status_code == 201

    users = client.get("/api/admin/users", headers=headers).json()
    usernames = {u["username"] for u in users}
    assert {"admin", "bob"} <= usernames

    # duplicate username rejected
    dup = client.post(
        "/api/admin/users",
        headers=headers,
        json={"username": "bob", "password": "pw12345", "role": "VIEWER"},
    )
    assert dup.status_code == 409


def test_new_viewer_can_login(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    headers = _token(client, "admin")
    client.post(
        "/api/admin/users",
        headers=headers,
        json={"username": "bob", "password": "pw12345", "role": "VIEWER"},
    )

    login = client.post("/api/auth/login", data={"username": "bob", "password": "pw12345"})
    assert login.status_code == 200


def test_cannot_delete_last_admin(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    headers = _token(client, "admin")
    admin_id = db_session.scalar(select(User.id).where(User.username == "admin"))

    response = client.delete(f"/api/admin/users/{admin_id}", headers=headers)
    assert response.status_code == 400
    assert db_session.scalar(select(func.count()).select_from(User)) == 1


def test_scan_endpoint_runs(client: TestClient, db_session: Session, tmp_path, monkeypatch) -> None:
    _make_admin(db_session)
    headers = _token(client, "admin")
    # point the scanner at an empty temp dir via settings
    monkeypatch.setattr("app.core.config.settings.media_root", str(tmp_path))

    response = client.post("/api/admin/library/scan", headers=headers)
    assert response.status_code == 200
    assert response.json()["files_scanned"] == 0


def test_schedule_endpoint_returns_items(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    series = _make_library(db_session)
    headers = _token(client, "admin")

    items = client.get(
        "/api/admin/schedule", headers=headers, params={"channel_id": series.id, "limit": 5}
    ).json()
    assert len(items) == 5
    assert {item["channel_id"] for item in items} == {series.id}
    assert items[0]["series"] == "Friends"
    assert "start_time" in items[0]
    total = db_session.scalar(select(func.count()).select_from(ScheduleItem))
    assert total is not None and total > 5


def test_schedule_requires_a_channel(client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    headers = _token(client, "admin")

    assert client.get("/api/admin/schedule", headers=headers).status_code == 422
    unknown = client.get("/api/admin/schedule", headers=headers, params={"channel_id": 99})
    assert unknown.status_code == 404
