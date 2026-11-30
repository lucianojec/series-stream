from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ContentType = Literal["series", "documentary"]


class ChannelNow(BaseModel):
    channel_id: int
    channel_name: str
    content_type: ContentType
    episode_id: int
    series: str
    season: int
    episode: int
    title: str | None
    video_url: str
    # Naive UTC, like every time in the API.
    started_at: datetime
    ends_at: datetime
    offset_seconds: int
    duration_seconds: float | None


class ChannelSummary(BaseModel):
    id: int
    name: str
    content_type: ContentType
    # Videos that can be played right now.
    episode_count: int
    season_count: int
    current_title: str | None
    current_season: int
    current_episode: int
