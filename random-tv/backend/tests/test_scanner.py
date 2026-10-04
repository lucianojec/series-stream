from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.season import Season
from app.models.series import Series
from app.services.ffprobe import MediaInfo
from app.services.library_scanner import humanize_slug, scan_library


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


def test_missing_media_root_returns_empty_summary(db_session: Session, tmp_path: Path) -> None:
    summary = scan_library(db_session, media_root=tmp_path / "does-not-exist", probe=fake_probe)

    assert summary.files_scanned == 0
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

