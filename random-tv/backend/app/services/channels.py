"""Channel helpers shared by the public and the admin APIs."""
import re
import unicodedata
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutils import utcnow
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.schemas.channel import ChannelNow
from app.services.media_paths import (
    InvalidMediaPath,
    MediaRootUnavailable,
    ensure_root,
    media_root,
    resolve_inside,
)

NO_VIDEO_MESSAGE = "Nenhum vídeo disponível no momento."

STATUS_READY = "ready"
STATUS_WAITING_FILES = "waiting_files"
STATUS_FOLDER_MISSING = "folder_missing"
STATUS_ALL_DISABLED = "all_disabled"
STATUS_MEDIA_UNAVAILABLE = "media_unavailable"


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_") or "canal"


def episode_counts(db: Session, series_id: int) -> tuple[int, int, int]:
    """(registered, available, playable) episodes of a channel."""
    rows = db.execute(
        select(Episode.available, Episode.enabled, func.count())
        .where(Episode.series_id == series_id)
        .group_by(Episode.available, Episode.enabled)
    ).all()
    total = sum(count for _, _, count in rows)
    available = sum(count for is_available, _, count in rows if is_available)
    playable = sum(
        count for is_available, is_enabled, count in rows if is_available and is_enabled
    )
    return total, available, playable


def season_count(db: Session, series_id: int) -> int:
    return (
        db.scalar(
            select(func.count(func.distinct(Episode.season_number))).where(
                Episode.series_id == series_id
            )
        )
        or 0
    )


def channel_status(series: Series, available: int, playable: int) -> str:
    """Whether the channel has something to play; unrelated to ``series.enabled``."""
    root = media_root()
    try:
        ensure_root(root)
    except MediaRootUnavailable:
        return STATUS_MEDIA_UNAVAILABLE
    try:
        if not resolve_inside(root, series.folder_path).is_dir():
            return STATUS_FOLDER_MISSING
    except (InvalidMediaPath, OSError):
        return STATUS_FOLDER_MISSING
    if playable:
        return STATUS_READY
    return STATUS_ALL_DISABLED if available else STATUS_WAITING_FILES


def build_now(series: Series, item: ScheduleItem, now: datetime | None = None) -> ChannelNow:
    now = now or utcnow()
    episode = item.episode
    return ChannelNow(
        channel_id=series.id,
        channel_name=series.name,
        content_type=series.content_type,
        episode_id=episode.id,
        series=series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        video_url=f"{settings.media_url_prefix}/{episode.file_path}",
        started_at=item.start_time,
        ends_at=item.end_time,
        offset_seconds=max(0, int((now - item.start_time).total_seconds())),
        duration_seconds=episode.duration_seconds,
    )
