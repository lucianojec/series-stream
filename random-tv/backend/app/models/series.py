from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.engine.default import DefaultExecutionContext
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.episode import Episode
    from app.models.season import Season

CONTENT_SERIES = "series"
CONTENT_DOCUMENTARY = "documentary"


def _folder_from_slug(context: DefaultExecutionContext) -> str:
    # Same default the migration uses for existing rows.
    return context.get_current_parameters()["slug"]


class Series(Base):
    """A personal channel: either a series or a collection of documentaries."""

    __tablename__ = "series"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # The administrator's decision. Missing files never change it.
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    content_type: Mapped[str] = mapped_column(String(20), default=CONTENT_SERIES, nullable=False)
    # Folder with the videos, relative to MEDIA_ROOT ("/" as separator).
    folder_path: Mapped[str] = mapped_column(
        String(500), unique=True, index=True, nullable=False, default=_folder_from_slug
    )
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_scan_warnings: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    seasons: Mapped[list["Season"]] = relationship(
        back_populates="series", cascade="all, delete-orphan"
    )
    episodes: Mapped[list["Episode"]] = relationship(
        back_populates="series", cascade="all, delete-orphan"
    )
