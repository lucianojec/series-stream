"""SchedulerService: keep at least N hours of future programming in the DB.

Uses real episode durations (from ffprobe). Does not depend on FFmpeg running.
"""
import random
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.timeutils import utcnow
from app.models.episode import Episode
from app.models.schedule import STATUS_SCHEDULED, ScheduleItem
from app.services.randomizer import RandomizerService

# Fallback used only if an episode has no duration from ffprobe.
DEFAULT_DURATION_SECONDS = 1800.0

# Safety cap on how many items a single fill may create, to avoid a runaway
# loop when the library only contains very short clips.
MAX_ITEMS_PER_FILL = 5000


class SchedulerService:
    def __init__(self, db: Session, rng: random.Random | None = None) -> None:
        self.db = db
        self.randomizer = RandomizerService(db, rng)

    def _last_item(self) -> ScheduleItem | None:
        return self.db.scalar(
            select(ScheduleItem).order_by(ScheduleItem.start_time.desc()).limit(1)
        )

    def _fill(
        self,
        now: datetime,
        hours: int,
        cursor: datetime,
        previous_series_id: int | None,
        used_episode_ids: set[int],
        max_items: int,
    ) -> int:
        horizon = now + timedelta(hours=hours)
        created = 0
        while cursor < horizon and created < max_items:
            episode = self.randomizer.pick_next(previous_series_id, used_episode_ids)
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
            previous_series_id = episode.series_id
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
        if last is not None and last.end_time > now:
            cursor = last.end_time
            episode = self.db.get(Episode, last.episode_id)
            previous_series_id = episode.series_id if episode else None
        else:
            cursor = now
            previous_series_id = None

        used_episode_ids: set[int] = set(
            self.db.scalars(
                select(ScheduleItem.episode_id).where(ScheduleItem.end_time > now)
            )
        )
        return self._fill(now, hours, cursor, previous_series_id, used_episode_ids, max_items)

    def skip_current(self, now: datetime | None = None) -> ScheduleItem | None:
        """Skip the program on air and recompute the schedule from ``now``."""
        now = now or utcnow()
        current = self.current_item(now)

        # Remove the current program and everything scheduled after it.
        self.db.execute(delete(ScheduleItem).where(ScheduleItem.end_time > now))
        self.db.commit()

        if current is not None:
            episode = self.db.get(Episode, current.episode_id)
            used = {current.episode_id}
            previous_series_id = episode.series_id if episode else None
            self._fill(now, 24, now, previous_series_id, used, MAX_ITEMS_PER_FILL)
        else:
            self.ensure_schedule(now=now)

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
