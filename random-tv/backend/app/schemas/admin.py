from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.user import UserRole


class ProgramSummary(BaseModel):
    episode_id: int
    series: str
    season: int
    episode: int
    title: str | None
    started_at: datetime
    ends_at: datetime


class DashboardResponse(BaseModel):
    current: ProgramSummary | None
    next: ProgramSummary | None
    series_count: int
    episode_count: int
    library_hours: float


class SeriesAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    enabled: bool
    weight: int
    season_count: int
    episode_count: int


class SeriesUpdate(BaseModel):
    enabled: bool | None = None
    weight: int | None = None


class EpisodeAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    season_number: int
    episode_number: int
    title: str | None
    enabled: bool
    duration_seconds: float | None
    width: int | None
    height: int | None
    video_codec: str | None
    audio_codec: str | None


class SeriesDetail(BaseModel):
    id: int
    name: str
    slug: str
    enabled: bool
    weight: int
    episodes: list[EpisodeAdmin]


class EpisodeUpdate(BaseModel):
    enabled: bool | None = None
    title: str | None = None


class ScheduleItemAdmin(BaseModel):
    id: int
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
    errors: list[str]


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
