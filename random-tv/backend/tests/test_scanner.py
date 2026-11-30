import os
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.season import Season
from app.models.schedule import ScheduleItem
from app.models.series import CONTENT_DOCUMENTARY, Series
from app.services import library_scanner
from app.services.ffprobe import FFprobeError, FFprobeNotFound, MediaInfo
from app.services.library_scanner import ScanError, humanize_slug, scan_channel, scan_library
from app.services.media_paths import InvalidMediaPath, MediaRootUnavailable


def fake_probe(path: str | Path) -> MediaInfo:
    return MediaInfo(
        duration_seconds=1350.0,
        width=1920,
        height=1080,
        video_codec="h264",
        audio_codec="aac",
        bitrate=2_500_000,
        file_size_bytes=123_456,
    )


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x00")


def _make_library(root: Path) -> None:
    _touch(root / "friends" / "season_01" / "S01E01.mp4")
    _touch(root / "friends" / "season_01" / "S01E02.mp4")
    _touch(root / "modern_family" / "season_02" / "S02E03.mkv")
    # noise that must be ignored:
    _touch(root / "friends" / "season_01" / "poster.jpg")
    _touch(root / "friends" / "readme.txt")


def _count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_humanize_slug() -> None:
    assert humanize_slug("todo_mundo_odeia_o_chris") == "Todo Mundo Odeia O Chris"
    assert humanize_slug("the-big-bang-theory") == "The Big Bang Theory"


def test_scan_creates_series_seasons_episodes(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)

    summary = scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    assert _count(db_session, Series) == 2
    assert _count(db_session, Season) == 2
    assert _count(db_session, Episode) == 3
    assert summary.episodes_created == 3
    assert summary.files_scanned == 3


def test_scan_stores_ffprobe_metadata(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    episode = db_session.scalar(
        select(Episode)
        .join(Series)
        .where(Series.slug == "friends", Episode.season_number == 1, Episode.episode_number == 1)
    )
    assert episode is not None
    assert episode.file_path == "friends/season_01/S01E01.mp4"
    assert episode.duration_seconds == 1350.0
    assert episode.width == 1920
    assert episode.height == 1080
    assert episode.video_codec == "h264"
    assert episode.audio_codec == "aac"
    assert episode.bitrate == 2_500_000
    assert episode.title == "S01E01"
    assert episode.enabled is True


def test_scan_is_idempotent(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)
    second = scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    assert _count(db_session, Series) == 2
    assert _count(db_session, Episode) == 3
    assert second.episodes_created == 0
    assert second.episodes_updated == 3


def test_series_name_is_humanized(db_session: Session, tmp_path: Path) -> None:
    _touch(tmp_path / "todo_mundo_odeia_o_chris" / "season_01" / "S01E10.mp4")

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    series = db_session.scalar(
        select(Series).where(Series.slug == "todo_mundo_odeia_o_chris")
    )
    assert series is not None
    assert series.name == "Todo Mundo Odeia O Chris"


def test_missing_media_root_is_a_clear_failure(db_session: Session, tmp_path: Path) -> None:
    with pytest.raises(MediaRootUnavailable):
        scan_library(db_session, media_root=tmp_path / "does-not-exist", probe=fake_probe)

    assert _count(db_session, Series) == 0


def test_episodes_numbered_by_alphabetical_order(db_session: Session, tmp_path: Path) -> None:
    # Free-form file names with no SxxEyy pattern; order comes from the names.
    _touch(tmp_path / "chris" / "season_01" / "c - piloto.mp4")
    _touch(tmp_path / "chris" / "season_01" / "a - primeiro.mp4")
    _touch(tmp_path / "chris" / "season_01" / "b - segundo.mp4")

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    episodes = db_session.scalars(
        select(Episode)
        .join(Series)
        .where(Series.slug == "chris")
        .order_by(Episode.episode_number)
    ).all()
    assert [e.episode_number for e in episodes] == [1, 2, 3]
    assert [e.title for e in episodes] == ["a - primeiro", "b - segundo", "c - piloto"]
    assert episodes[0].file_path == "chris/season_01/a - primeiro.mp4"


def test_season_number_taken_from_folder_name(db_session: Session, tmp_path: Path) -> None:
    _touch(tmp_path / "chris" / "season_01" / "ep.mp4")
    _touch(tmp_path / "chris" / "season_03" / "ep.mp4")

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    seasons = sorted(
        s.season_number for s in db_session.scalars(select(Season))
    )
    assert seasons == [1, 3]


def test_videos_without_season_folder_become_season_one(
    db_session: Session, tmp_path: Path
) -> None:
    _touch(tmp_path / "chris" / "beta.mp4")
    _touch(tmp_path / "chris" / "alpha.mp4")

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    episodes = db_session.scalars(
        select(Episode).join(Series).where(Series.slug == "chris").order_by(Episode.episode_number)
    ).all()
    assert [(e.season_number, e.episode_number) for e in episodes] == [(1, 1), (1, 2)]
    assert [e.title for e in episodes] == ["alpha", "beta"]


# ----------------------------- Channels -----------------------------
def _channel(db: Session, folder: str, **fields) -> Series:
    series = Series(name=folder.title(), slug=folder.replace("/", "-"), folder_path=folder, **fields)
    db.add(series)
    db.commit()
    return series


def _episodes(db: Session, series: Series) -> list[Episode]:
    return list(
        db.scalars(
            select(Episode)
            .where(Episode.series_id == series.id)
            .order_by(Episode.season_number, Episode.episode_number)
        )
    )


def _paths(db: Session, series: Series, available: bool = True) -> list[str]:
    return [e.file_path for e in _episodes(db, series) if e.available is available]


def test_scan_channel_only_touches_its_folder(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)
    friends = _channel(db_session, "friends")

    summary = scan_channel(db_session, friends, tmp_path, fake_probe)

    assert summary.episodes_created == 2
    assert _count(db_session, Series) == 1
    assert {e.series_id for e in db_session.scalars(select(Episode))} == {friends.id}
    assert friends.last_scan_at is not None
    # The channel goes on air as soon as it has something to play.
    assert _count(db_session, ScheduleItem) > 0


def test_library_scan_does_not_duplicate_registered_channels(
    db_session: Session, tmp_path: Path
) -> None:
    _make_library(tmp_path)
    _touch(tmp_path / "docs" / "nature" / "a.mp4")
    friends = _channel(db_session, "friends")
    nested = _channel(db_session, "docs/nature", content_type=CONTENT_DOCUMENTARY)

    for _ in range(2):
        scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    folders = sorted(db_session.scalars(select(Series.folder_path)))
    assert folders == ["docs/nature", "friends", "modern_family"]
    assert len(_episodes(db_session, friends)) == 2
    assert len(_episodes(db_session, nested)) == 1


def test_library_scan_ignores_folders_without_videos(db_session: Session, tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    _touch(tmp_path / "texts" / "readme.txt")

    scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    assert _count(db_session, Series) == 0


def test_documentaries_are_a_flat_list(db_session: Session, tmp_path: Path) -> None:
    for name in ("b.mp4", "sub 7/a.mkv", "c.webm"):
        _touch(tmp_path / "docs" / name)
    docs = _channel(db_session, "docs", content_type=CONTENT_DOCUMENTARY)

    scan_channel(db_session, docs, tmp_path, fake_probe)

    episodes = _episodes(db_session, docs)
    assert [(e.season_number, e.episode_number) for e in episodes] == [(1, 1), (1, 2), (1, 3)]
    assert [e.title for e in episodes] == ["b", "c", "a"]


def test_removed_file_becomes_unavailable_and_comes_back(
    db_session: Session, tmp_path: Path
) -> None:
    for n in (1, 2, 3):
        _touch(tmp_path / "friends" / "season_01" / f"S01E0{n}.mp4")
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, tmp_path, fake_probe)
    before = [(e.id, e.episode_number, e.file_path) for e in _episodes(db_session, friends)]
    middle = _episodes(db_session, friends)[1]
    middle.title = "Edited by the admin"
    middle.enabled = False
    db_session.commit()
    file = tmp_path / "friends" / "season_01" / "S01E02.mp4"

    file.unlink()
    summary = scan_channel(db_session, friends, tmp_path, fake_probe)

    assert summary.episodes_unavailable == 1
    assert any("S01E02" in warning for warning in friends.last_scan_warnings)
    assert middle.available is False
    assert friends.enabled is True
    scheduled = set(db_session.scalars(select(ScheduleItem.episode_id)))
    assert middle.id not in scheduled

    _touch(file)
    summary = scan_channel(db_session, friends, tmp_path, fake_probe)

    assert summary.episodes_restored == 1
    assert middle.available is True
    assert middle.enabled is False  # the admin's decision is kept
    assert middle.title == "Edited by the admin"
    after = [(e.id, e.episode_number, e.file_path) for e in _episodes(db_session, friends)]
    assert after == before


def test_new_file_takes_its_alphabetical_place(db_session: Session, tmp_path: Path) -> None:
    season = tmp_path / "friends" / "season_01"
    _touch(season / "S01E01.mp4")
    _touch(season / "S01E03.mp4")
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, tmp_path, fake_probe)
    last_id = _episodes(db_session, friends)[-1].id

    _touch(season / "S01E02.mp4")
    _touch(season / "S01E00.mp4")
    scan_channel(db_session, friends, tmp_path, fake_probe)

    episodes = _episodes(db_session, friends)
    assert [e.title for e in episodes] == ["S01E00", "S01E01", "S01E02", "S01E03"]
    assert [e.episode_number for e in episodes] == [1, 2, 3, 4]
    assert episodes[-1].id == last_id


def test_folders_sharing_a_season_number_do_not_overwrite_each_other(
    db_session: Session, tmp_path: Path
) -> None:
    _touch(tmp_path / "friends" / "season_01" / "a.mp4")
    _touch(tmp_path / "friends" / "season_01 extras" / "b.mp4")
    friends = _channel(db_session, "friends")

    scan_channel(db_session, friends, tmp_path, fake_probe)

    assert len(_paths(db_session, friends)) == 2


def test_one_bad_file_does_not_stop_the_scan(db_session: Session, tmp_path: Path) -> None:
    for n in (1, 2, 3):
        _touch(tmp_path / "friends" / "season_01" / f"S01E0{n}.mp4")
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, tmp_path, fake_probe)

    def picky_probe(path: str | Path) -> MediaInfo:
        if Path(path).name == "S01E01.mp4":
            raise FFprobeError("corrupted")
        return fake_probe(path)

    summary = scan_channel(db_session, friends, tmp_path, picky_probe)

    assert len(summary.errors) == 1
    assert "friends/season_01/S01E01.mp4" in summary.errors[0]
    assert str(tmp_path) not in summary.errors[0]
    assert _paths(db_session, friends, available=False) == ["friends/season_01/S01E01.mp4"]
    assert len(_paths(db_session, friends)) == 2


def test_missing_folder_keeps_the_channel_and_its_records(
    db_session: Session, tmp_path: Path
) -> None:
    _make_library(tmp_path)
    scan_library(db_session, media_root=tmp_path, probe=fake_probe)
    friends = db_session.scalar(select(Series).where(Series.slug == "friends"))
    other = db_session.scalar(select(Series).where(Series.slug == "modern_family"))
    shutil.rmtree(tmp_path / "friends")

    summary = scan_channel(db_session, friends, tmp_path, fake_probe)

    assert any("Pasta não encontrada" in warning for warning in summary.warnings)
    assert friends.enabled is True
    assert len(_paths(db_session, friends, available=False)) == 2
    assert len(_paths(db_session, other)) == 1


@pytest.mark.parametrize("failure", ["missing", "empty"])
def test_failed_mount_preserves_everything(
    db_session: Session, tmp_path: Path, failure: str
) -> None:
    _make_library(tmp_path)
    scan_library(db_session, media_root=tmp_path, probe=fake_probe)
    friends = db_session.scalar(select(Series).where(Series.slug == "friends"))
    root = tmp_path / "unmounted"
    if failure == "empty":
        root.mkdir()
        (root / ".gitkeep").touch()

    for scan in (
        lambda: scan_library(db_session, root, fake_probe),
        lambda: scan_channel(db_session, friends, root, fake_probe),
    ):
        with pytest.raises(MediaRootUnavailable):
            scan()

    assert all(db_session.scalars(select(Episode.available)))


def test_mount_lost_during_the_scan_preserves_everything(
    db_session: Session, tmp_path: Path
) -> None:
    root = tmp_path / "media"
    _make_library(root)
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, root, fake_probe)

    def failing_probe(path: str | Path) -> MediaInfo:
        if root.exists():
            shutil.rmtree(root)
        raise FFprobeError("gone")

    with pytest.raises((MediaRootUnavailable, ScanError)):
        scan_channel(db_session, friends, root, failing_probe)

    assert len(_paths(db_session, friends)) == 2


def test_missing_ffprobe_is_not_taken_as_broken_files(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, tmp_path, fake_probe)

    def no_ffprobe(path: str | Path) -> MediaInfo:
        raise FFprobeNotFound("not installed")

    with pytest.raises(ScanError):
        scan_channel(db_session, friends, tmp_path, no_ffprobe)

    assert len(_paths(db_session, friends)) == 2


def test_unreadable_subfolder_keeps_what_it_held(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _touch(tmp_path / "friends" / "season_01" / "a.mp4")
    _touch(tmp_path / "friends" / "season_02" / "b.mp4")
    friends = _channel(db_session, "friends")
    scan_channel(db_session, friends, tmp_path, fake_probe)
    real_walk = library_scanner.walk_videos

    def denied(folder: Path):
        listing = real_walk(folder)
        listing.files = [f for f in listing.files if f.parent.name != "season_02"]
        listing.unreadable = [folder / "season_02"]
        return listing

    monkeypatch.setattr(library_scanner, "walk_videos", denied)
    scan_channel(db_session, friends, tmp_path, fake_probe)

    assert len(_paths(db_session, friends)) == 2


def test_scan_refuses_folder_outside_the_root(db_session: Session, tmp_path: Path) -> None:
    root = tmp_path / "media"
    _touch(root / "friends" / "a.mp4")
    _touch(tmp_path / "secret" / "a.mp4")
    for index, folder in enumerate(["../secret", (tmp_path / "secret").as_posix()]):
        channel = Series(name="Bad", slug=f"bad-{index}", folder_path=folder)
        db_session.add(channel)
        db_session.commit()
        with pytest.raises(InvalidMediaPath):
            scan_channel(db_session, channel, root, fake_probe)

    assert _count(db_session, Episode) == 0


def test_scan_never_follows_links(db_session: Session, tmp_path: Path) -> None:
    root = tmp_path / "media"
    _touch(tmp_path / "secret" / "season_01" / "stolen.mp4")
    _touch(root / "friends" / "season_01" / "a.mp4")
    _link_dir(root / "friends" / "season_02", tmp_path / "secret" / "season_01")
    _link_dir(root / "linked", tmp_path / "secret")
    friends = _channel(db_session, "friends")
    linked = _channel(db_session, "linked")

    summary = scan_channel(db_session, friends, root, fake_probe)
    with pytest.raises(InvalidMediaPath):
        scan_channel(db_session, linked, root, fake_probe)

    assert _paths(db_session, friends) == ["friends/season_01/a.mp4"]
    assert any("link" in warning for warning in summary.warnings)


def _link_dir(link: Path, target: Path) -> None:
    """A directory link that needs no special privilege on Windows (junction)."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_scan_never_writes_to_the_library(db_session: Session, tmp_path: Path) -> None:
    _make_library(tmp_path)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    for file in files:
        file.chmod(0o444)
    before = {f: (f.stat().st_mtime_ns, f.stat().st_mode, f.read_bytes()) for f in files}

    for _ in range(2):
        scan_library(db_session, media_root=tmp_path, probe=fake_probe)

    after = {f: (f.stat().st_mtime_ns, f.stat().st_mode, f.read_bytes()) for f in files}
    assert after == before
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == files
    for file in files:
        file.chmod(0o644)
