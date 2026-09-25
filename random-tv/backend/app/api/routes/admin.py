from typing import Annotated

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
    DashboardResponse,
    EpisodeUpdate,
    ProgramSummary,
    ScanResponse,
    ScheduleItemAdmin,
    SeriesAdmin,
    SeriesDetail,
    SeriesUpdate,
    SettingsResponse,
    UserAdmin,
    UserCreate,
    UserUpdate,
)
from app.schemas.channel import ChannelNow
from app.services.library_scanner import scan_library
from app.services.scheduler import SchedulerService

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

DbDep = Annotated[Session, Depends(get_db)]


def _program_summary(db: Session, item: ScheduleItem | None) -> ProgramSummary | None:
    if item is None:
        return None
    episode = db.get(Episode, item.episode_id)
    if episode is None:
        return None
    return ProgramSummary(
        episode_id=episode.id,
        series=episode.series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        started_at=item.start_time,
        ends_at=item.end_time,
    )


def _schedule_item_admin(episode: Episode, item: ScheduleItem) -> ScheduleItemAdmin:
    return ScheduleItemAdmin(
        id=item.id,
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
    scheduler.ensure_schedule()
    now = utcnow()

    series_count = db.scalar(select(func.count()).select_from(Series)) or 0
    episode_count = db.scalar(select(func.count()).select_from(Episode)) or 0
    total_seconds = (
        db.scalar(
            select(func.coalesce(func.sum(Episode.duration_seconds), 0.0)).where(
                Episode.enabled.is_(True)
            )
        )
        or 0.0
    )

    return DashboardResponse(
        current=_program_summary(db, scheduler.current_item(now)),
        next=_program_summary(db, scheduler.next_item(now)),
        series_count=series_count,
        episode_count=episode_count,
        library_hours=round(total_seconds / 3600.0, 2),
    )


# ----------------------------- Series -----------------------------
@router.get("/series", response_model=list[SeriesAdmin])
def list_series(db: DbDep) -> list[SeriesAdmin]:
    series_list = db.scalars(select(Series).order_by(Series.name)).all()
    return [
        SeriesAdmin(
            id=s.id,
            name=s.name,
            slug=s.slug,
            enabled=s.enabled,
            weight=s.weight,
            season_count=len(s.seasons),
            episode_count=len(s.episodes),
        )
        for s in series_list
    ]


@router.get("/series/{series_id}", response_model=SeriesDetail)
def series_detail(series_id: int, db: DbDep) -> SeriesDetail:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Series not found")
    episodes = sorted(series.episodes, key=lambda e: (e.season_number, e.episode_number))
    return SeriesDetail(
        id=series.id,
        name=series.name,
        slug=series.slug,
        enabled=series.enabled,
        weight=series.weight,
        episodes=episodes,  # type: ignore[arg-type]
    )


@router.patch("/series/{series_id}", response_model=SeriesAdmin)
def update_series(series_id: int, payload: SeriesUpdate, db: DbDep) -> SeriesAdmin:
    series = db.get(Series, series_id)
    if series is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Series not found")
    if payload.enabled is not None:
        series.enabled = payload.enabled
    if payload.weight is not None:
        series.weight = max(1, payload.weight)
    db.commit()
    db.refresh(series)
    return SeriesAdmin(
        id=series.id,
        name=series.name,
        slug=series.slug,
        enabled=series.enabled,
        weight=series.weight,
        season_count=len(series.seasons),
        episode_count=len(series.episodes),
    )


@router.patch("/episodes/{episode_id}")
def update_episode(episode_id: int, payload: EpisodeUpdate, db: DbDep) -> dict[str, bool]:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")
    if payload.enabled is not None:
        episode.enabled = payload.enabled
    if payload.title is not None:
        episode.title = payload.title
    db.commit()
    return {"ok": True}


# ----------------------------- Library -----------------------------
@router.post("/library/scan", response_model=ScanResponse)
def scan(db: DbDep) -> ScanResponse:
    summary = scan_library(db)
    return ScanResponse(
        files_scanned=summary.files_scanned,
        series_created=summary.series_created,
        seasons_created=summary.seasons_created,
        episodes_created=summary.episodes_created,
        episodes_updated=summary.episodes_updated,
        errors=summary.errors,
    )


# ----------------------------- Schedule -----------------------------
@router.get("/schedule", response_model=list[ScheduleItemAdmin])
def schedule(db: DbDep, limit: int = 50) -> list[ScheduleItemAdmin]:
    scheduler = SchedulerService(db)
    scheduler.ensure_schedule()
    items = scheduler.upcoming(limit=limit)
    result: list[ScheduleItemAdmin] = []
    for item in items:
        episode = db.get(Episode, item.episode_id)
        if episode is not None:
            result.append(_schedule_item_admin(episode, item))
    return result


@router.post("/channel/skip", response_model=ChannelNow)
def skip(db: DbDep) -> ChannelNow:
    scheduler = SchedulerService(db)
    scheduler.ensure_schedule()
    current = scheduler.skip_current()
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No programming available to skip"
        )
    now = utcnow()
    episode = db.get(Episode, current.episode_id)
    assert episode is not None
    offset_seconds = max(0, int((now - current.start_time).total_seconds()))
    return ChannelNow(
        episode_id=episode.id,
        series=episode.series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        video_url=f"{settings.media_url_prefix}/{episode.file_path}",
        started_at=current.start_time,
        ends_at=current.end_time,
        offset_seconds=offset_seconds,
        duration_seconds=episode.duration_seconds,
    )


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
        schedule_horizon_hours=24,
        series_count=db.scalar(select(func.count()).select_from(Series)) or 0,
        episode_count=db.scalar(select(func.count()).select_from(Episode)) or 0,
        scheduled_items=db.scalar(select(func.count()).select_from(ScheduleItem)) or 0,
    )
