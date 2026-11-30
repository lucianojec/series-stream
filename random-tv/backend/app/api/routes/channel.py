from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.timeutils import utcnow
from app.models.series import Series
from app.schemas.channel import ChannelNow, ChannelSummary
from app.services.channels import NO_VIDEO_MESSAGE, build_now, episode_counts, season_count
from app.services.scheduler import SchedulerService

router = APIRouter(tags=["channel"], dependencies=[Depends(get_current_user)])

DbDep = Annotated[Session, Depends(get_db)]


@router.get("/channels", response_model=list[ChannelSummary])
def list_channels(db: DbDep) -> list[ChannelSummary]:
    """Channels that can be watched now: enabled and with something to play."""
    scheduler = SchedulerService(db)
    now = utcnow()
    result: list[ChannelSummary] = []
    for series in db.scalars(
        select(Series).where(Series.enabled.is_(True)).order_by(Series.name, Series.id)
    ).all():
        item = scheduler.resolve_current(series, now)
        if item is None:
            continue
        _, _, playable = episode_counts(db, series.id)
        result.append(
            ChannelSummary(
                id=series.id,
                name=series.name,
                content_type=series.content_type,  # type: ignore[arg-type]
                episode_count=playable,
                season_count=season_count(db, series.id),
                current_title=item.episode.title,
                current_season=item.episode.season_number,
                current_episode=item.episode.episode_number,
            )
        )
    return result


@router.get("/channels/{channel_id}/now", response_model=ChannelNow)
def channel_now(channel_id: int, db: DbDep) -> ChannelNow:
    series = db.get(Series, channel_id)
    if series is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Canal não encontrado.")
    if not series.enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Este canal está desabilitado no momento."
        )
    now = utcnow()
    item = SchedulerService(db).resolve_current(series, now)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_VIDEO_MESSAGE)
    return build_now(series, item, now)


@router.get("/channel/now", deprecated=True)
def legacy_channel_now() -> None:
    """The old single channel. Kept only to tell outdated TV apps what to do."""
    raise HTTPException(
        status.HTTP_410_GONE,
        detail="Atualize o aplicativo: agora é preciso escolher um canal.",
    )
