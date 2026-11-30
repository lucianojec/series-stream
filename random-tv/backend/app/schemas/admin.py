from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import UserRole
from app.schemas.channel import ContentType


class ProgramSummary(BaseModel):
    episode_id: int
    series: str
    season: int
    episode: int
    title: str | None
    started_at: datetime
    ends_at: datetime


class ChannelOverview(BaseModel):
    """State of one channel: what it is, whether it can be watched and what is on."""

    id: int
    name: str
    content_type: ContentType
    enabled: bool
    status: str
    available_count: int
    current: ProgramSummary | None
    next: ProgramSummary | None


class DashboardResponse(BaseModel):
    channels: list[ChannelOverview]
    series_count: int
    episode_count: int
    library_hours: float


class SeriesAdmin(BaseModel):
    id: int
    name: str
    slug: str
    content_type: ContentType
    folder_path: str
    enabled: bool
    status: str
    weight: int
    season_count: int
    episode_count: int
    available_count: int
    last_scan_at: datetime | None
    last_scan_warnings: list[str]


class SeriesCreate(BaseModel):
    name: str = Field(max_length=255)
    content_type: ContentType = "series"
    folder_path: str
    enabled: bool = True


class SeriesUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    content_type: ContentType | None = None
    folder_path: str | None = None
    enabled: bool | None = None
    weight: int | None = None


class EpisodeAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    season_number: int
    episode_number: int
    title: str | None
    file_path: str
    enabled: bool
    available: bool
    duration_seconds: float | None
    width: int | None
    height: int | None
    video_codec: str | None
    audio_codec: str | None


class SeriesDetail(SeriesAdmin):
    episodes: list[EpisodeAdmin]


class EpisodeUpdate(BaseModel):
    enabled: bool | None = None
    title: str | None = None


class ScheduleItemAdmin(BaseModel):
    id: int
    channel_id: int
    episode_id: int
    series: str
    season: int
    episode: int
    title: str | None
    start_time: datetime
    end_time: datetime
    status: str


class ScanResponse(BaseModel):
    files_scanned: int
    series_created: int
    seasons_created: int
    episodes_created: int
    episodes_updated: int
    episodes_restored: int
    episodes_unavailable: int
    errors: list[str]
    warnings: list[str]


class ChannelScanResponse(ScanResponse):
    channel: SeriesAdmin


class MediaFolderAdmin(BaseModel):
    path: str
    video_count: int
    # Channel that already uses this folder, if any.
    channel: str | None


class MediaFoldersResponse(BaseModel):
    media_root: str
    folders: list[MediaFolderAdmin]


class UserAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole
    active: bool


class UserCreate(BaseModel):
    username: str
    password: str
    role: UserRole = UserRole.VIEWER


class UserUpdate(BaseModel):
    password: str | None = None
    role: UserRole | None = None
    active: bool | None = None


class SettingsResponse(BaseModel):
    media_root: str
    media_url_prefix: str
    access_token_expire_minutes: int
    schedule_horizon_hours: int
    series_count: int
    episode_count: int
    scheduled_items: int
