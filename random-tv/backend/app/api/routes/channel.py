from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.timeutils import utcnow
from app.models.user import User
from app.schemas.channel import ChannelNow
from app.services.scheduler import SchedulerService

router = APIRouter(prefix="/channel", tags=["channel"])


@router.get("/now", response_model=ChannelNow)
def channel_now(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChannelNow:
    scheduler = SchedulerService(db)
    scheduler.ensure_schedule(hours=24)

    now = utcnow()
    item = scheduler.current_item(now)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No programming available. Add videos and run the library scanner.",
        )

    episode = item.episode
    series = episode.series
    offset_seconds = max(0, int((now - item.start_time).total_seconds()))

    return ChannelNow(
        episode_id=episode.id,
        series=series.name,
        season=episode.season_number,
        episode=episode.episode_number,
        title=episode.title,
        video_url=f"{settings.media_url_prefix}/{episode.file_path}",
        started_at=item.start_time,
        ends_at=item.end_time,
        offset_seconds=offset_seconds,
        duration_seconds=episode.duration_seconds,
    )
