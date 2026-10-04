"""LibraryScanner: walk the media root and register series/seasons/episodes.

Expected layout:
    <media_root>/<any series folder>/<any season folder>/<any video file>

Folder and file names are free-form. Series come from the top-level folders,
seasons from their sub-folders (the season number is taken from the first
number in the folder name, falling back to its position), and episodes are
numbered by the alphabetical order of the video files inside each season, so
files never need to be renamed.

Metadata (duration, resolution, codecs, bitrate, size) is read via ffprobe.
The scan never modifies or converts the video files.
"""
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.episode import Episode
from app.models.season import Season
from app.models.series import Series
from app.services.ffprobe import FFprobeError, MediaInfo, probe_media

logger = logging.getLogger(__name__)

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".m4v", ".avi", ".mov"}
SEASON_NUMBER_RE = re.compile(r"\d+")

ProbeFn = Callable[[str | Path], MediaInfo]


@dataclass
class ScanSummary:
    files_scanned: int = 0
    series_created: int = 0
    seasons_created: int = 0
    episodes_created: int = 0
    episodes_updated: int = 0
    errors: list[str] = field(default_factory=list)


def humanize_slug(slug: str) -> str:
    return slug.replace("_", " ").replace("-", " ").strip().title()


def _get_or_create_series(db: Session, slug: str, summary: ScanSummary) -> Series:
    series = db.scalar(select(Series).where(Series.slug == slug))
    if series is None:
        series = Series(name=humanize_slug(slug), slug=slug, enabled=True, weight=1)
        db.add(series)
        db.flush()
        summary.series_created += 1
    return series


def _ensure_season(db: Session, series_id: int, season_number: int, summary: ScanSummary) -> None:
    season = db.scalar(
        select(Season).where(
            Season.series_id == series_id, Season.season_number == season_number
        )
    )
    if season is None:
        db.add(Season(series_id=series_id, season_number=season_number))
        db.flush()
        summary.seasons_created += 1


def _upsert_episode(
    db: Session,
    series_id: int,
    season_number: int,
    episode_number: int,
    file_path: str,
    title: str,
    info: MediaInfo,
    summary: ScanSummary,
) -> None:
    episode = db.scalar(
        select(Episode).where(
            Episode.series_id == series_id,
            Episode.season_number == season_number,
            Episode.episode_number == episode_number,
        )
    )
    created = episode is None
    if episode is None:
        episode = Episode(
            series_id=series_id,
            season_number=season_number,
            episode_number=episode_number,
            enabled=True,
        )
        db.add(episode)

    if not episode.title:
        episode.title = title or f"S{season_number:02d}E{episode_number:02d}"
    episode.file_path = file_path
    episode.duration_seconds = info.duration_seconds
    episode.width = info.width
    episode.height = info.height
    episode.video_codec = info.video_codec
    episode.audio_codec = info.audio_codec
    episode.bitrate = info.bitrate
    episode.file_size_bytes = info.file_size_bytes
    db.flush()

    if created:
        summary.episodes_created += 1
    else:
        summary.episodes_updated += 1


def _parse_season_number(name: str, ordinal: int) -> int:
    match = SEASON_NUMBER_RE.search(name)
    return int(match.group()) if match else ordinal


def _video_files(folder: Path) -> list[Path]:
    return sorted(
        (
            p
            for p in folder.rglob("*")
            if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
        ),
        key=lambda p: p.as_posix().lower(),
    )


def _scan_season(
    db: Session,
    root: Path,
    series: Series,
    season_number: int,
    files: list[Path],
    probe: ProbeFn,
    summary: ScanSummary,
) -> None:
    if not files:
        return
    _ensure_season(db, series.id, season_number, summary)

    episode_number = 0
    for file in files:
        summary.files_scanned += 1
        try:
            info = probe(file)
        except FFprobeError as exc:
            summary.errors.append(str(exc))
            logger.warning("ffprobe error: %s", exc)
            continue

        episode_number += 1
        rel_path = file.relative_to(root).as_posix()
        _upsert_episode(
            db, series.id, season_number, episode_number, rel_path, file.stem, info, summary
        )


def _scan_series(
    db: Session,
    root: Path,
    series: Series,
    series_dir: Path,
    probe: ProbeFn,
    summary: ScanSummary,
) -> None:
    season_dirs = sorted(
        (p for p in series_dir.iterdir() if p.is_dir()),
        key=lambda p: p.name.lower(),
    )
    if season_dirs:
        for ordinal, season_dir in enumerate(season_dirs, start=1):
            season_number = _parse_season_number(season_dir.name, ordinal)
            _scan_season(
                db, root, series, season_number, _video_files(season_dir), probe, summary
            )
    else:
        # No sub-folders: treat every video directly under the series as season 1.
        _scan_season(db, root, series, 1, _video_files(series_dir), probe, summary)


def scan_library(
    db: Session,
    media_root: str | Path | None = None,
    probe: ProbeFn = probe_media,
) -> ScanSummary:
    root = Path(media_root or settings.media_root)
    summary = ScanSummary()

    if not root.is_dir():
        logger.warning("Media root %s does not exist", root)
        return summary

    for series_dir in sorted(
        (p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower()
    ):
        series = _get_or_create_series(db, series_dir.name, summary)
        _scan_series(db, root, series, series_dir, probe, summary)

    db.commit()
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    db = SessionLocal()
    try:
        summary = scan_library(db)
    finally:
        db.close()
    print(
        "Scan complete: "
        f"files={summary.files_scanned} "
        f"series_created={summary.series_created} "
        f"seasons_created={summary.seasons_created} "
        f"episodes_created={summary.episodes_created} "
        f"episodes_updated={summary.episodes_updated} "
        f"errors={len(summary.errors)}"
    )


if __name__ == "__main__":
    main()
