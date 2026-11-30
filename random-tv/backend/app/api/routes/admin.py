import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.config import settings
from app.core.database import get_db
from app.core.security import hash_password
from app.core.timeutils import utcnow
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.models.user import User, UserRole
from app.schemas.admin import (
    ChannelOverview,
    ChannelScanResponse,
    DashboardResponse,
    EpisodeUpdate,
    MediaFolderAdmin,
    MediaFoldersResponse,
    ProgramSummary,
    ScanResponse,
    ScheduleItemAdmin,
    SeriesAdmin,
    SeriesCreate,
    SeriesDetail,
    SeriesUpdate,
    SettingsResponse,
    UserAdmin,
    UserCreate,
    UserUpdate,
)
from app.schemas.channel import ChannelNow
from app.services.channels import (
    NO_VIDEO_MESSAGE,
    build_now,
    channel_status,
    episode_counts,
    season_count,
    slugify,
)
from app.services.library_scanner import (
    ScanError,
    ScanSummary,
    scan_channel,
    scan_library,
    unique_slug,
)
from app.services.media_paths import (
    FileCheck,
    InvalidMediaPath,
    MediaRootUnavailable,
    canonical_folder,
    check_file,
    folders_overlap,
    list_folders,
    media_root,
    normalize_folder,
    resolve_inside,
)
from app.services.scheduler import SCHEDULE_HORIZON_HOURS, SchedulerService

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

DbDep = Annotated[Session, Depends(get_db)]

# Two scans at once would register the same files twice.
_scan_lock = threading.Lock()


def _get_series(db: Session, series_id: int) -> Series:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Canal não encontrado.")
    return series


def _series_fields(db: Session, series: Series) -> dict[str, Any]:
    total, available, playable = episode_counts(db, series.id)
    return {
        "id": series.id,
        "name": series.name,
        "slug": series.slug,
        "content_type": series.content_type,
        "folder_path": series.folder_path,
        "enabled": series.enabled,
        "status": channel_status(series, available, playable),
        "weight": series.weight,
        "season_count": season_count(db, series.id),
        "episode_count": total,
        "available_count": available,
        "last_scan_at": series.last_scan_at,
        "last_scan_warnings": series.last_scan_warnings or [],
    }


def _series_admin(db: Session, series: Series) -> SeriesAdmin:
    return SeriesAdmin(**_series_fields(db, series))


def _program_summary(item: ScheduleItem | None) -> ProgramSummary | None:
    if item is None:
        return None
    episode = item.episode
    return ProgramSummary(
        episode_id=episode.id,
        series=episode.series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        started_at=item.start_time,
        ends_at=item.end_time,
    )


def _schedule_item_admin(item: ScheduleItem) -> ScheduleItemAdmin:
    episode = item.episode
    return ScheduleItemAdmin(
        id=item.id,
        channel_id=item.series_id,
        episode_id=episode.id,
        series=episode.series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        start_time=item.start_time,
        end_time=item.end_time,
        status=item.status,
    )


# ----------------------------- Dashboard -----------------------------
@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(db: DbDep) -> DashboardResponse:
    scheduler = SchedulerService(db)
    now = utcnow()

    channels: list[ChannelOverview] = []
    for series in db.scalars(select(Series).order_by(Series.name, Series.id)).all():
        current = _program_summary(scheduler.resolve_current(series, now))
        following = scheduler.next_item(series.id, now) if current is not None else None
        _, available, playable = episode_counts(db, series.id)
        channels.append(
            ChannelOverview(
                id=series.id,
                name=series.name,
                content_type=series.content_type,  # type: ignore[arg-type]
                enabled=series.enabled,
                status=channel_status(series, available, playable),
                available_count=available,
                current=current,
                next=_program_summary(following),
            )
        )

    series_count = db.scalar(select(func.count()).select_from(Series)) or 0
    episode_count = db.scalar(select(func.count()).select_from(Episode)) or 0
    total_seconds = (
        db.scalar(
            select(func.coalesce(func.sum(Episode.duration_seconds), 0.0)).where(
                Episode.enabled.is_(True), Episode.available.is_(True)
            )
        )
        or 0.0
    )

    return DashboardResponse(
        channels=channels,
        series_count=series_count,
        episode_count=episode_count,
        library_hours=round(total_seconds / 3600.0, 2),
    )


# ----------------------------- Series (channels) -----------------------------
def _valid_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Informe o nome de exibição.")
    return name


def _valid_folder(db: Session, value: str, series_id: int | None = None) -> str:
    """Normalize a folder sent by the browser, refusing whatever leaves MEDIA_ROOT.

    The folder does not have to exist yet: the channel stays pending until it does.
    """
    root = media_root()
    try:
        folder = normalize_folder(value)
        resolve_inside(root, folder)
        folder = canonical_folder(root, folder)
    except InvalidMediaPath as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    for other in db.scalars(select(Series)):
        if other.id != series_id and folders_overlap(folder, other.folder_path):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=f"A pasta já pertence ao canal “{other.name}” ({other.folder_path}).",
            )
    return folder


def _move_episodes(db: Session, series: Series, folder: str) -> None:
    """Keep the records when the admin points the channel to another folder."""
    prefix = f"{series.folder_path}/"
    episodes = list(db.scalars(select(Episode).where(Episode.series_id == series.id)))
    targets = [f"{folder}/{e.file_path.removeprefix(prefix)}" for e in episodes]
    # Paths are unique: free the old ones first, as a folder may move into itself.
    for episode in episodes:
        episode.file_path = f"//moving/{episode.id}"
    db.flush()
    for episode, target in zip(episodes, targets):
        episode.file_path = target
        # Only a scan makes an episode available again.
        if check_file(episode.file_path) is FileCheck.MISSING:
            episode.available = False
    series.folder_path = folder


@router.get("/series", response_model=list[SeriesAdmin])
def list_series(db: DbDep) -> list[SeriesAdmin]:
    series_list = db.scalars(select(Series).order_by(Series.name, Series.id)).all()
    return [_series_admin(db, s) for s in series_list]


@router.post("/series", response_model=SeriesAdmin, status_code=status.HTTP_201_CREATED)
def create_series(payload: SeriesCreate, db: DbDep) -> SeriesAdmin:
    name = _valid_name(payload.name)
    series = Series(
        name=name,
        slug=unique_slug(db, slugify(name)),
        content_type=payload.content_type,
        folder_path=_valid_folder(db, payload.folder_path),
        enabled=payload.enabled,
        weight=1,
    )
    db.add(series)
    db.commit()
    return _series_admin(db, series)


@router.get("/series/{series_id}", response_model=SeriesDetail)
def series_detail(series_id: int, db: DbDep) -> SeriesDetail:
    series = _get_series(db, series_id)
    episodes = sorted(series.episodes, key=lambda e: (e.season_number, e.episode_number))
    return SeriesDetail(
        **_series_fields(db, series),
        episodes=episodes,  # type: ignore[arg-type]
    )


@router.patch("/series/{series_id}", response_model=SeriesAdmin)
def update_series(series_id: int, payload: SeriesUpdate, db: DbDep) -> SeriesAdmin:
    series = _get_series(db, series_id)
    name = _valid_name(payload.name) if payload.name is not None else series.name
    folder = series.folder_path
    if payload.folder_path is not None and payload.folder_path.strip() != folder:
        folder = _valid_folder(db, payload.folder_path, series.id)

    content_type = payload.content_type or series.content_type

    if folder != series.folder_path or content_type != series.content_type:
        # Not while a scan is reading the old folder.
        with _scanning(db):
            scheduler = SchedulerService(db)
            scheduler.ensure_schedule(series)
            if folder != series.folder_path:
                _move_episodes(db, series, folder)
            series.content_type = content_type
            scheduler.recompose(series)

    series.name = name
    if payload.enabled is not None:
        series.enabled = payload.enabled
    if payload.weight is not None:
        series.weight = max(1, payload.weight)
    db.commit()
    return _series_admin(db, series)


@router.patch("/episodes/{episode_id}")
def update_episode(episode_id: int, payload: EpisodeUpdate, db: DbDep) -> dict[str, bool]:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")
    if payload.enabled is not None and payload.enabled != episode.enabled:
        series = episode.series
        scheduler = SchedulerService(db)
        scheduler.ensure_schedule(series)
        episode.enabled = payload.enabled
        scheduler.recompose(series)
    if payload.title is not None:
        episode.title = payload.title
    db.commit()
    return {"ok": True}


# ----------------------------- Library -----------------------------
@contextmanager
def _scanning(db: Session) -> Iterator[None]:
    if not _scan_lock.acquire(blocking=False):
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Já existe um scan em andamento. Aguarde."
        )
    try:
        yield
    except InvalidMediaPath as exc:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except (MediaRootUnavailable, ScanError) as exc:
        # Nothing was changed: the known videos keep their state.
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    finally:
        _scan_lock.release()


def _scan_fields(summary: ScanSummary) -> dict[str, Any]:
    return {
        "files_scanned": summary.files_scanned,
        "series_created": summary.series_created,
        "seasons_created": summary.seasons_created,
        "episodes_created": summary.episodes_created,
        "episodes_updated": summary.episodes_updated,
        "episodes_restored": summary.episodes_restored,
        "episodes_unavailable": summary.episodes_unavailable,
        "errors": summary.errors,
        "warnings": summary.warnings,
    }


@router.get("/media/folders", response_model=MediaFoldersResponse)
def media_folders(db: DbDep) -> MediaFoldersResponse:
    """Folders of the mounted library, relative to MEDIA_ROOT."""
    try:
        folders = list_folders()
    except MediaRootUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    channels = list(db.scalars(select(Series)))
    return MediaFoldersResponse(
        media_root=settings.media_root,
        folders=[
            MediaFolderAdmin(
                path=folder.path,
                video_count=folder.video_count,
                channel=next(
                    (c.name for c in channels if folders_overlap(folder.path, c.folder_path)),
                    None,
                ),
            )
            for folder in folders
        ],
    )


@router.post("/library/scan", response_model=ScanResponse)
def scan(db: DbDep) -> ScanResponse:
    with _scanning(db):
        summary = scan_library(db)
    return ScanResponse(**_scan_fields(summary))


@router.post("/series/{series_id}/scan", response_model=ChannelScanResponse)
def scan_series(series_id: int, db: DbDep) -> ChannelScanResponse:
    series = _get_series(db, series_id)
    with _scanning(db):
        summary = scan_channel(db, series)
    return ChannelScanResponse(**_scan_fields(summary), channel=_series_admin(db, series))


# ----------------------------- Schedule -----------------------------
@router.get("/schedule", response_model=list[ScheduleItemAdmin])
def schedule(db: DbDep, channel_id: int, limit: int = 50) -> list[ScheduleItemAdmin]:
    series = _get_series(db, channel_id)
    scheduler = SchedulerService(db)
    now = utcnow()
    if scheduler.resolve_current(series, now) is None:
        return []
    return [_schedule_item_admin(item) for item in scheduler.upcoming(series.id, now, limit)]


@router.post("/channels/{channel_id}/skip", response_model=ChannelNow)
def skip(channel_id: int, db: DbDep) -> ChannelNow:
    """Skip the program on air on one channel; the others are not affected."""
    series = _get_series(db, channel_id)
    now = utcnow()
    current = SchedulerService(db).skip_current(series, now)
    if current is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_VIDEO_MESSAGE)
    return build_now(series, current, now)


# ----------------------------- Users -----------------------------
@router.get("/users", response_model=list[UserAdmin])
def list_users(db: DbDep) -> list[User]:
    return list(db.scalars(select(User).order_by(User.username)))


@router.post("/users", response_model=UserAdmin, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, db: DbDep) -> User:
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserAdmin)
def update_user(user_id: int, payload: UserUpdate, db: DbDep) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    if payload.role is not None:
        user.role = payload.role
    if payload.active is not None:
        user.active = payload.active
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: DbDep) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    admin_count = db.scalar(
        select(func.count()).select_from(User).where(User.role == UserRole.ADMIN)
    )
    if user.role == UserRole.ADMIN and admin_count is not None and admin_count <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete the last admin"
        )
    db.delete(user)
    db.commit()


# ----------------------------- Settings -----------------------------
@router.get("/settings", response_model=SettingsResponse)
def get_settings(db: DbDep) -> SettingsResponse:
    return SettingsResponse(
        media_root=settings.media_root,
        media_url_prefix=settings.media_url_prefix,
        access_token_expire_minutes=settings.access_token_expire_minutes,
        schedule_horizon_hours=SCHEDULE_HORIZON_HOURS,
        series_count=db.scalar(select(func.count()).select_from(Series)) or 0,
        episode_count=db.scalar(select(func.count()).select_from(Episode)) or 0,
        scheduled_items=db.scalar(select(func.count()).select_from(ScheduleItem)) or 0,
    )
