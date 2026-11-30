"""Registration of channels by the admin: folders, scans and states."""
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import admin as admin_routes
from app.core.config import settings
from app.core.security import hash_password
from app.models.series import Series
from app.models.user import User, UserRole
from app.services import library_scanner
from app.services.ffprobe import MediaInfo


def _login(client: TestClient, db: Session, username: str, role: UserRole) -> dict[str, str]:
    db.add(User(username=username, password_hash=hash_password("secret123"), role=role))
    db.commit()
    token = client.post(
        "/api/auth/login", data={"username": username, "password": "secret123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(client: TestClient, db_session: Session) -> dict[str, str]:
    return _login(client, db_session, "admin", UserRole.ADMIN)


@pytest.fixture
def media(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "media"
    root.mkdir()
    (root / "keep").mkdir()
    monkeypatch.setattr(settings, "media_root", str(root))
    monkeypatch.setattr(
        library_scanner,
        "probe_media",
        lambda path: MediaInfo(duration_seconds=1200.0, video_codec="h264"),
    )
    return root


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x00")


def _create(client: TestClient, headers: dict[str, str], **fields) -> dict:
    payload = {"name": "Friends", "content_type": "series", "folder_path": "friends", **fields}
    response = client.post("/api/admin/series", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _scan(client: TestClient, headers: dict[str, str], channel_id: int) -> dict:
    response = client.post(f"/api/admin/series/{channel_id}/scan", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _channels(client: TestClient, headers: dict[str, str]) -> list[str]:
    return [c["name"] for c in client.get("/api/channels", headers=headers).json()]


def test_register_scan_and_watch(client: TestClient, admin: dict, media: Path) -> None:
    _touch(media / "friends" / "season_01" / "S01E01.mp4")
    _touch(media / "friends" / "season_01" / "S01E02.mp4")

    created = _create(client, admin)
    assert created["status"] == "waiting_files"
    assert _channels(client, admin) == []  # not ready before a scan

    result = _scan(client, admin, created["id"])

    assert result["files_scanned"] == 2
    assert result["episodes_created"] == 2
    assert result["errors"] == []
    assert result["channel"]["status"] == "ready"
    assert result["channel"]["available_count"] == 2
    assert _channels(client, admin) == ["Friends"]
    now = client.get(f"/api/channels/{created['id']}/now", headers=admin).json()
    assert now["channel_name"] == "Friends"


def test_scanning_again_does_not_duplicate(client: TestClient, admin: dict, media: Path) -> None:
    _touch(media / "friends" / "season_01" / "S01E01.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])

    assert _scan(client, admin, created["id"])["episodes_created"] == 0
    full = client.post("/api/admin/library/scan", headers=admin).json()
    assert (full["series_created"], full["episodes_created"]) == (0, 0)
    assert len(client.get("/api/admin/series", headers=admin).json()) == 1


def test_pending_channel_waits_for_its_files(client: TestClient, admin: dict, media: Path) -> None:
    created = _create(client, admin)
    assert created["status"] == "folder_missing"
    assert created["enabled"] is True

    result = _scan(client, admin, created["id"])
    assert result["channel"]["status"] == "folder_missing"
    assert result["warnings"]

    (media / "friends").mkdir()
    assert _scan(client, admin, created["id"])["channel"]["status"] == "waiting_files"
    assert _channels(client, admin) == []

    _touch(media / "friends" / "a.mp4")
    assert _scan(client, admin, created["id"])["channel"]["status"] == "ready"
    assert _channels(client, admin) == ["Friends"]


def test_removed_folder_hides_the_channel_until_it_is_back(
    client: TestClient, admin: dict, media: Path
) -> None:
    _touch(media / "friends" / "a.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])
    shutil.move(media / "friends", media.parent / "away")

    result = _scan(client, admin, created["id"])
    assert result["channel"]["status"] == "folder_missing"
    assert result["channel"]["enabled"] is True
    assert result["channel"]["episode_count"] == 1
    assert _channels(client, admin) == []

    shutil.move(media.parent / "away", media / "friends")
    assert _scan(client, admin, created["id"])["episodes_restored"] == 1
    assert _channels(client, admin) == ["Friends"]


def test_unavailable_root_fails_clearly_and_keeps_the_state(
    client: TestClient, admin: dict, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _touch(media / "friends" / "a.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])
    monkeypatch.setattr(settings, "media_root", str(media.parent / "unmounted"))

    for url in ("/api/admin/library/scan", f"/api/admin/series/{created['id']}/scan"):
        response = client.post(url, headers=admin)
        assert response.status_code == 503
        assert "não está acessível" in response.json()["detail"]
    assert client.get("/api/admin/media/folders", headers=admin).status_code == 503

    (channel,) = client.get("/api/admin/series", headers=admin).json()
    assert channel["status"] == "media_unavailable"
    assert channel["available_count"] == 1


@pytest.mark.parametrize(
    "folder",
    [
        "",
        "   ",
        "/",
        ".",
        "..",
        "../secret",
        "friends/../../secret",
        "friends/./x",
        "/etc",
        "//server/share",
        "C:/Windows",
        "C:videos",
        "C:\\Windows",
        "..\\secret",
        "\\\\server\\share",
        "friends\x00",
        "a" * 600,
    ],
)
def test_folders_outside_the_root_are_refused(
    client: TestClient, db_session: Session, admin: dict, media: Path, folder: str
) -> None:
    _touch(media.parent / "secret" / "a.mp4")
    payload = {"name": "Bad", "content_type": "series", "folder_path": folder}

    response = client.post("/api/admin/series", headers=admin, json=payload)

    assert response.status_code == 400
    assert db_session.scalars(select(Series)).all() == []

    created = _create(client, admin, name="Good", folder_path="good")
    changed = client.patch(
        f"/api/admin/series/{created['id']}", headers=admin, json={"folder_path": folder}
    )
    assert changed.status_code == 400
    assert db_session.scalar(select(Series.folder_path)) == "good"


def test_linked_folders_are_refused_and_not_listed(
    client: TestClient, admin: dict, media: Path
) -> None:
    secret = media.parent / "secret"
    _touch(secret / "inner" / "a.mp4")
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(secret), str(media / "linked"))
    else:
        (media / "linked").symlink_to(secret, target_is_directory=True)

    for folder in ("linked", "linked/inner"):
        payload = {"name": "Bad", "content_type": "series", "folder_path": folder}
        assert client.post("/api/admin/series", headers=admin, json=payload).status_code == 400
    listed = client.get("/api/admin/media/folders", headers=admin).json()["folders"]
    assert [f["path"] for f in listed] == ["keep"]


def test_folder_listing_is_relative_to_the_root(
    client: TestClient, admin: dict, media: Path
) -> None:
    _touch(media / "friends" / "season_01" / "S01E01.mp4")
    _touch(media / "friends" / "season_01" / "cover.jpg")
    _create(client, admin)

    body = client.get("/api/admin/media/folders", headers=admin).json()

    assert body["media_root"] == str(media)
    assert {f["path"]: (f["video_count"], f["channel"]) for f in body["folders"]} == {
        "friends": (1, "Friends"),
        "friends/season_01": (1, "Friends"),
        "keep": (0, None),
    }


def test_two_channels_cannot_share_a_folder(client: TestClient, admin: dict, media: Path) -> None:
    _create(client, admin, folder_path="friends/all")

    for folder in ("friends/all", "friends/all/", "friends", "friends/all/season_01", "FRIENDS"):
        payload = {"name": "Other", "content_type": "series", "folder_path": folder}
        assert client.post("/api/admin/series", headers=admin, json=payload).status_code == 409
    # A similar name is another folder.
    _create(client, admin, name="Other", folder_path="friends/all_2")


def test_same_display_name_gets_its_own_slug(client: TestClient, admin: dict, media: Path) -> None:
    first = _create(client, admin, name="Documentários", folder_path="a")
    second = _create(client, admin, name="Documentários", folder_path="b")

    assert first["slug"] == "documentarios"
    assert second["slug"] != first["slug"]


@pytest.mark.parametrize("name", ["", "   "])
def test_name_is_required(client: TestClient, admin: dict, media: Path, name: str) -> None:
    payload = {"name": name, "content_type": "series", "folder_path": "friends"}
    assert client.post("/api/admin/series", headers=admin, json=payload).status_code == 400


def test_unknown_content_type_is_refused(client: TestClient, admin: dict, media: Path) -> None:
    payload = {"name": "X", "content_type": "movies", "folder_path": "x"}
    assert client.post("/api/admin/series", headers=admin, json=payload).status_code == 422


def test_moving_the_folder_keeps_the_records(
    client: TestClient, db_session: Session, admin: dict, media: Path
) -> None:
    _touch(media / "friends" / "a.mp4")
    _touch(media / "friends" / "b.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])
    url = f"/api/admin/series/{created['id']}"
    ids = [e["id"] for e in client.get(url, headers=admin).json()["episodes"]]
    (media / "shows").mkdir()
    shutil.move(media / "friends", media / "shows" / "friends")

    changed = client.patch(url, headers=admin, json={"folder_path": "shows/friends"})

    assert changed.status_code == 200
    assert changed.json()["status"] == "ready"
    result = _scan(client, admin, created["id"])
    assert (result["episodes_created"], result["episodes_updated"]) == (0, 2)
    assert [e["id"] for e in client.get(url, headers=admin).json()["episodes"]] == ids


def test_changing_type_renumbers_without_losing_records(
    client: TestClient, admin: dict, media: Path
) -> None:
    for season in (1, 2):
        _touch(media / "friends" / f"season_0{season}" / "a.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])
    url = f"/api/admin/series/{created['id']}"
    ids = {e["id"] for e in client.get(url, headers=admin).json()["episodes"]}

    client.patch(url, headers=admin, json={"content_type": "documentary"})
    _scan(client, admin, created["id"])

    episodes = client.get(url, headers=admin).json()["episodes"]
    assert {e["id"] for e in episodes} == ids
    assert [(e["season_number"], e["episode_number"]) for e in episodes] == [(1, 1), (1, 2)]


def test_disabling_hides_the_channel(client: TestClient, admin: dict, media: Path) -> None:
    _touch(media / "friends" / "a.mp4")
    created = _create(client, admin, enabled=False)
    _scan(client, admin, created["id"])
    assert _channels(client, admin) == []

    client.patch(f"/api/admin/series/{created['id']}", headers=admin, json={"enabled": True})
    assert _channels(client, admin) == ["Friends"]


def test_all_episodes_disabled(client: TestClient, admin: dict, media: Path) -> None:
    _touch(media / "friends" / "a.mp4")
    created = _create(client, admin)
    _scan(client, admin, created["id"])
    detail = client.get(f"/api/admin/series/{created['id']}", headers=admin).json()
    episode_id = detail["episodes"][0]["id"]

    client.patch(f"/api/admin/episodes/{episode_id}", headers=admin, json={"enabled": False})

    (channel,) = client.get("/api/admin/series", headers=admin).json()
    assert channel["status"] == "all_disabled"
    assert _channels(client, admin) == []
    skip = client.post(f"/api/admin/channels/{created['id']}/skip", headers=admin)
    assert skip.status_code == 404
    schedule = client.get(
        "/api/admin/schedule", headers=admin, params={"channel_id": created["id"]}
    )
    assert schedule.json() == []


def test_only_one_scan_at_a_time(client: TestClient, admin: dict, media: Path) -> None:
    created = _create(client, admin)
    with admin_routes._scan_lock:
        for url in ("/api/admin/library/scan", f"/api/admin/series/{created['id']}/scan"):
            assert client.post(url, headers=admin).status_code == 409


def test_registration_is_restricted_to_admins(
    client: TestClient, db_session: Session, media: Path
) -> None:
    viewer = _login(client, db_session, "viewer", UserRole.VIEWER)
    calls = [
        ("POST", "/api/admin/series"),
        ("PATCH", "/api/admin/series/1"),
        ("POST", "/api/admin/series/1/scan"),
        ("POST", "/api/admin/library/scan"),
        ("GET", "/api/admin/media/folders"),
        ("GET", "/api/admin/schedule?channel_id=1"),
        ("POST", "/api/admin/channels/1/skip"),
    ]
    for method, url in calls:
        assert client.request(method, url, headers=viewer, json={}).status_code == 403
        assert client.request(method, url, json={}).status_code == 401
