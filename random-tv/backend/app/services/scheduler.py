"""SchedulerService: keep at least N hours of future programming in the DB.

Uses real episode durations (from ffprobe). Does not depend on FFmpeg running.
"""
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.timeutils import utcnow
from app.models.schedule import STATUS_SCHEDULED, ScheduleItem
from app.services.programmer import SequentialProgrammer

# Fallback used only if an episode has no duration from ffprobe.
DEFAULT_DURATION_SECONDS = 1800.0

# Safety cap on how many items a single fill may create, to avoid a runaway
# loop when the library only contains very short clips.
MAX_ITEMS_PER_FILL = 5000


class SchedulerService:
    def __init__(self, db: Session, block_size: int | None = None) -> None:
        self.db = db
        self.programmer = SequentialProgrammer(db, block_size)

    def _last_item(self) -> ScheduleItem | None:
        return self.db.scalar(
            select(ScheduleItem).order_by(ScheduleItem.start_time.desc()).limit(1)
        )

    def _fill(self, now: datetime, hours: int, cursor: datetime, max_items: int) -> int:
        horizon = now + timedelta(hours=hours)
        created = 0
        while cursor < horizon and created < max_items:
            episode = self.programmer.pick_next()
            if episode is None:
                break

            duration = episode.duration_seconds or DEFAULT_DURATION_SECONDS
            end = cursor + timedelta(seconds=duration)
            self.db.add(
                ScheduleItem(
                    episode_id=episode.id,
                    start_time=cursor,
                    end_time=end,
                    status=STATUS_SCHEDULED,
                )
            )
            cursor = end
            created += 1

        self.db.commit()
        return created

    def ensure_schedule(
        self, hours: int = 24, now: datetime | None = None, max_items: int = MAX_ITEMS_PER_FILL
    ) -> int:
        """Fill the schedule so it covers at least ``hours`` from ``now``.

        Returns the number of schedule items created.
        """
        now = now or utcnow()

        last = self._last_item()
        cursor = last.end_time if last is not None and last.end_time > now else now

        self.programmer.prime()
        return self._fill(now, hours, cursor, max_items)

    def skip_current(self, now: datetime | None = None) -> ScheduleItem | None:
        """Skip the program on air and recompute the schedule from ``now``."""
        now = now or utcnow()
        current = self.current_item(now)

        # Drop everything scheduled after the current program and cut the
        # current one short so the next episode in the sequence starts now.
        self.db.execute(delete(ScheduleItem).where(ScheduleItem.start_time > now))
        if current is not None:
            current.end_time = now
        self.db.commit()

        self.programmer.prime()
        self._fill(now, 24, now, MAX_ITEMS_PER_FILL)

        return self.current_item(now)

    def current_item(self, now: datetime | None = None) -> ScheduleItem | None:
        now = now or utcnow()
        return self.db.scalar(
            select(ScheduleItem)
            .where(ScheduleItem.start_time <= now, ScheduleItem.end_time > now)
            .order_by(ScheduleItem.start_time.desc())
            .limit(1)
        )

    def next_item(self, now: datetime | None = None) -> ScheduleItem | None:
        now = now or utcnow()
        return self.db.scalar(
            select(ScheduleItem)
            .where(ScheduleItem.start_time > now)
            .order_by(ScheduleItem.start_time.asc())
            .limit(1)
        )

    def upcoming(self, now: datetime | None = None, limit: int = 20) -> list[ScheduleItem]:
        now = now or utcnow()
        return list(
            self.db.scalars(
                select(ScheduleItem)
                .where(ScheduleItem.end_time > now)
                .order_by(ScheduleItem.start_time.asc())
                .limit(limit)
            )
        )
