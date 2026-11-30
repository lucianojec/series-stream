"""LibraryScanner: register the videos of each channel's folder.

Expected layout:
    <media_root>/<series folder>/<any season folder>/<any video file>
    <media_root>/<documentary folder>/<any video file, in sub-folders or not>

Folder and file names are free-form. In a series, seasons come from the
sub-folders (the season number is taken from the first number in the folder name,
falling back to its position), and episodes are numbered by the alphabetical
order of the video files inside each season, so files never need to be renamed.
A documentary collection is a single flat list.

An episode is identified by its file. Files that disappear, or that cannot be
read anymore, only become unavailable: the records are kept and come back when a
later scan finds the file again.

Metadata (duration, resolution, codecs, bitrate, size) is read via ffprobe.
The scan never modifies, moves or converts the video files.
"""
import logging
import math
import re
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.timeutils import utcnow
from app.models.episode import Episode
from app.models.season import Season
from app.models.series import CONTENT_DOCUMENTARY, Series
from app.services.ffprobe import FFprobeNotFound, MediaInfo, probe_media
from app.services.media_paths import (
    InvalidMediaPath,
    MediaRootUnavailable,
    ensure_root,
    folders_overlap,
    is_root_empty,
    media_root as configured_root,
    normalize_folder,
    resolve_inside,
    sort_key,
    subfolders,
    walk_videos,
)
from app.services.scheduler import SchedulerService

logger = logging.getLogger(__name__)

SEASON_NUMBER_RE = re.compile(r"\d+")

MAX_PATH_LENGTH = 1000
MAX_TITLE_LENGTH = 500
MAX_SLUG_LENGTH = 255
MAX_SEASON_NUMBER = 999_999
# How many warnings of the last scan are kept for the admin.
MAX_STORED_WARNINGS = 100

ProbeFn = Callable[[str | Path], MediaInfo]


class ScanError(RuntimeError):
    """The scan could not be trusted, so nothing was changed."""


@dataclass
class ScanSummary:
    files_scanned: int = 0
    series_created: int = 0
    seasons_created: int = 0
    episodes_created: int = 0
    episodes_updated: int = 0
    episodes_restored: int = 0
    episodes_unavailable: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add(self, other: "ScanSummary") -> None:
        self.files_scanned += other.files_scanned
        self.series_created += other.series_created
        self.seasons_created += other.seasons_created
        self.episodes_created += other.episodes_created
        self.episodes_updated += other.episodes_updated
        self.episodes_restored += other.episodes_restored
        self.episodes_unavailable += other.episodes_unavailable
        self.errors += other.errors
        self.warnings += other.warnings


def humanize_slug(slug: str) -> str:
    return slug.replace("_", " ").replace("-", " ").strip().title()


def unique_slug(db: Session, base: str) -> str:
    base = base[: MAX_SLUG_LENGTH - 8]
    slug, suffix = base, 1
    while db.scalar(select(Series.id).where(Series.slug == slug)) is not None:
        suffix += 1
        slug = f"{base}-{suffix}"
    return slug


def _printable(text: str) -> str:
    # File names on Linux may hold bytes that are not valid text.
    return text.encode("utf-8", "replace").decode("utf-8")


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _parse_season_number(name: str, ordinal: int) -> int:
    match = SEASON_NUMBER_RE.search(name)
    number = int(match.group()) if match else ordinal
    return number if number <= MAX_SEASON_NUMBER else ordinal


def _assign_seasons(
    series: Series, folder: Path, files: list[Path], summary: ScanSummary
) -> dict[Path, int]:
    """Season of each file of the channel."""
    if series.content_type == CONTENT_DOCUMENTARY:
        return dict.fromkeys(files, 1)

    try:
        season_dirs = subfolders(folder)
    except OSError as exc:
        raise ScanError(f"Não foi possível ler a pasta {series.folder_path}.") from exc
    if not season_dirs:
        # No sub-folders: treat every video directly under the series as season 1.
        return dict.fromkeys(files, 1)

    numbers = {
        season_dir.name: _parse_season_number(season_dir.name, ordinal)
        for ordinal, season_dir in enumerate(season_dirs, start=1)
    }
    seasons: dict[Path, int] = {}
    loose = 0
    for file in files:
        parts = file.relative_to(folder).parts
        if len(parts) == 1:
            loose += 1
        elif parts[0] in numbers:
            seasons[file] = numbers[parts[0]]
    if loose:
        summary.warnings.append(
            f"{loose} vídeo(s) fora das pastas de temporada em {series.folder_path} "
            "foram ignorados."
        )
    return seasons


def _probe_file(
    file: Path, relative: str, probe: ProbeFn, summary: ScanSummary
) -> MediaInfo | None:
    summary.files_scanned += 1
    try:
        relative.encode("utf-8")
        if len(relative) > MAX_PATH_LENGTH:
            raise ValueError("caminho longo demais")
        info = probe(file)
    except FFprobeNotFound as exc:
        raise ScanError(str(exc)) from exc
    except UnicodeEncodeError:
        summary.errors.append(f"{_printable(relative)}: nome de arquivo inválido")
        return None
    except Exception as exc:  # noqa: BLE001  one bad file must not stop the others
        logger.warning("Could not analyse %s: %s", relative, exc)
        summary.errors.append(_printable(f"{relative}: {exc}"))
        return None
    duration = info.duration_seconds
    if duration is not None and not (math.isfinite(duration) and duration > 0):
        info.duration_seconds = None
    return info


def _apply_metadata(episode: Episode, info: MediaInfo, title: str) -> None:
    if not episode.title:
        episode.title = title[:MAX_TITLE_LENGTH]
    episode.duration_seconds = info.duration_seconds
    episode.width = info.width
    episode.height = info.height
    episode.video_codec = info.video_codec
    episode.audio_codec = info.audio_codec
    episode.bitrate = info.bitrate
    episode.file_size_bytes = info.file_size_bytes


def _ensure_seasons(
    db: Session, series_id: int, numbers: set[int], summary: ScanSummary
) -> None:
    existing = set(
        db.scalars(select(Season.season_number).where(Season.series_id == series_id))
    )
    for number in sorted(numbers - existing):
        db.add(Season(series_id=series_id, season_number=number))
        summary.seasons_created += 1


def _renumber(db: Session, episodes: list[Episode], seasons: dict[str, int]) -> None:
    """Number the episodes of each season by the alphabetical order of their files.

    Unavailable episodes keep their place, so numbers do not shift while a file is gone.
    """
    by_season: dict[int, list[Episode]] = defaultdict(list)
    for episode in episodes:
        by_season[seasons.get(episode.file_path, episode.season_number)].append(episode)

    changes: list[tuple[Episode, int, int]] = []
    for season, members in by_season.items():
        members.sort(key=lambda e: (sort_key(e.file_path), e.file_path))
        for number, episode in enumerate(members, start=1):
            if (episode.season_number, episode.episode_number) != (season, number):
                changes.append((episode, season, number))

    # (series, season, number) is unique: park the numbers before assigning the new ones.
    parked = min([0, *(e.episode_number for e in episodes)])
    for episode, _, _ in changes:
        parked -= 1
        episode.episode_number = parked
    db.flush()
    for episode, season, number in changes:
        episode.season_number = season
        episode.episode_number = number
    db.flush()


def _check_root(db: Session, root: Path) -> None:
    ensure_root(root)
    if not is_root_empty(root):
        return
    known = db.scalar(
        select(func.count()).select_from(Episode).where(Episode.available.is_(True))
    )
    if known:
        raise MediaRootUnavailable(
            f"A raiz de mídia {root.as_posix()} está vazia, mas há vídeos cadastrados. "
            "Verifique se a pasta do computador está montada no Docker."
        )


def _folder_exists(folder: Path, name: str) -> bool:
    try:
        folder.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as exc:
        raise ScanError(f"Não foi possível ler a pasta {name}.") from exc
    return folder.is_dir()


def scan_channel(
    db: Session,
    series: Series,
    media_root: str | Path | None = None,
    probe: ProbeFn | None = None,
) -> ScanSummary:
    """Scan the folder of one channel and rebuild only its schedule.

    Raises ``MediaRootUnavailable``, ``ScanError`` or ``InvalidMediaPath`` without
    changing anything when the result of the scan could not be trusted.
    """
    root = Path(media_root) if media_root else configured_root()
    probe = probe or probe_media
    summary = ScanSummary()

    _check_root(db, root)
    folder = resolve_inside(root, series.folder_path)
    exists = _folder_exists(folder, series.folder_path)

    seasons: dict[str, int] = {}
    infos: dict[str, MediaInfo] = {}
    unknown: list[str] = []
    if exists:
        listing = walk_videos(folder)
        if folder in listing.unreadable:
            raise ScanError(f"Não foi possível ler a pasta {series.folder_path}.")
        for path in listing.unreadable:
            unknown.append(_relative(path, root))
            summary.warnings.append(
                _printable(f"{_relative(path, root)}: sem acesso, conteúdo mantido como estava")
            )
        for path in listing.links:
            summary.warnings.append(
                _printable(f"{_relative(path, root)}: link simbólico ignorado")
            )
        for file, season in _assign_seasons(series, folder, listing.files, summary).items():
            relative = _relative(file, root)
            info = _probe_file(file, relative, probe, summary)
            if info is not None:
                infos[relative] = info
                seasons[relative] = season
        # The mount may have failed halfway, which would look like a lot of removed files.
        _check_root(db, root)
        if not _folder_exists(folder, series.folder_path):
            raise ScanError(f"A pasta {series.folder_path} desapareceu durante o scan.")
        if not listing.files:
            summary.warnings.append(f"Nenhum vídeo encontrado em {series.folder_path}.")
    else:
        summary.warnings.append(f"Pasta não encontrada: {series.folder_path}")

    # Bring the schedule up to now before the library changes under it.
    scheduler = SchedulerService(db)
    scheduler.ensure_schedule(series)

    episodes = list(db.scalars(select(Episode).where(Episode.series_id == series.id)))
    by_path = {episode.file_path: episode for episode in episodes}

    for episode in episodes:
        if episode.file_path in infos:
            continue
        if any(
            episode.file_path == path or episode.file_path.startswith(f"{path}/")
            for path in unknown
        ):
            continue
        if episode.available:
            summary.episodes_unavailable += 1
            summary.warnings.append(f"Vídeo indisponível: {episode.file_path}")
        episode.available = False

    parked = min([0, *(e.episode_number for e in episodes)])
    for relative, info in infos.items():
        episode = by_path.get(relative)
        if episode is None:
            parked -= 1
            episode = Episode(
                series_id=series.id,
                season_number=seasons[relative],
                episode_number=parked,  # numbered below
                file_path=relative,
                enabled=True,
            )
            db.add(episode)
            episodes.append(episode)
            summary.episodes_created += 1
        else:
            summary.episodes_updated += 1
            if not episode.available:
                summary.episodes_restored += 1
        episode.available = True
        _apply_metadata(episode, info, Path(relative).stem)
    db.flush()

    _renumber(db, episodes, seasons)
    _ensure_seasons(db, series.id, set(seasons.values()), summary)
    series.last_scan_at = utcnow()
    series.last_scan_warnings = [*summary.errors, *summary.warnings][:MAX_STORED_WARNINGS]
    scheduler.recompose(series)
    return summary


def _register_new_folders(db: Session, root: Path, summary: ScanSummary) -> list[Series]:
    """Top-level folders with videos that belong to no channel yet become series."""
    try:
        folders = subfolders(root)
    except OSError as exc:
        raise MediaRootUnavailable(
            f"A raiz de mídia {root.as_posix()} não está acessível."
        ) from exc

    taken = list(db.scalars(select(Series.folder_path)))
    created: list[Series] = []
    for folder in folders:
        name = folder.name
        if name.startswith((".", "$")) or any(
            folders_overlap(path, name) for path in taken
        ):
            continue
        try:
            name.encode("utf-8")
            valid = normalize_folder(name) == name
        except (InvalidMediaPath, UnicodeEncodeError):
            valid = False
        if not valid:
            summary.warnings.append(_printable(f"{name}: nome de pasta não suportado"))
            continue
        if not walk_videos(folder).files:
            continue
        series = Series(
            name=humanize_slug(name)[:255] or name[:255],
            slug=unique_slug(db, name),
            enabled=True,
            weight=1,
            folder_path=name,
        )
        db.add(series)
        db.flush()
        summary.series_created += 1
        created.append(series)
    db.commit()
    return created


def scan_library(
    db: Session,
    media_root: str | Path | None = None,
    probe: ProbeFn | None = None,
) -> ScanSummary:
    """Scan every registered channel, and register new top-level folders as series."""
    root = Path(media_root) if media_root else configured_root()
    summary = ScanSummary()
    _check_root(db, root)

    channels = list(db.scalars(select(Series).order_by(Series.name)))
    channels += _register_new_folders(db, root, summary)
    for series in channels:
        try:
            summary.add(scan_channel(db, series, root, probe))
        except (ScanError, InvalidMediaPath) as exc:
            db.rollback()
            summary.errors.append(f"{series.name}: {exc}")
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    db = SessionLocal()
    try:
        summary = scan_library(db)
    except MediaRootUnavailable as exc:
        print(f"Scan failed: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        db.close()
    print(
        "Scan complete: "
        f"files={summary.files_scanned} "
        f"series_created={summary.series_created} "
        f"seasons_created={summary.seasons_created} "
        f"episodes_created={summary.episodes_created} "
        f"episodes_updated={summary.episodes_updated} "
        f"episodes_restored={summary.episodes_restored} "
        f"episodes_unavailable={summary.episodes_unavailable} "
        f"errors={len(summary.errors)}"
    )
    for message in [*summary.errors, *summary.warnings]:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
