from datetime import datetime

from pydantic import BaseModel


class ChannelNow(BaseModel):
    episode_id: int
    series: str
    season: int
    episode: int
    title: str | None
    video_url: str
    started_at: datetime
    ends_at: datetime
    offset_seconds: int
    duration_seconds: float | None
