from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.episode import Episode

STATUS_SCHEDULED = "scheduled"
STATUS_PLAYED = "played"
STATUS_SKIPPED = "skipped"


class ScheduleItem(Base):
    """One airing of an episode in the schedule of its channel (``series_id``)."""

    __tablename__ = "schedule_items"
    __table_args__ = (
        # Also keeps two simultaneous requests from extending the same schedule.
        UniqueConstraint("series_id", "sequence", name="uq_schedule_series_sequence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[int] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), nullable=False, index=True
    )
    episode_id: Mapped[int] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Position in the channel's schedule, and the pass over the collection it belongs to.
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    cycle: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_SCHEDULED)

    episode: Mapped["Episode"] = relationship()
