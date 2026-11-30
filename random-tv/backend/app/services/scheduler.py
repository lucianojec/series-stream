"""SchedulerService: keep the schedule of each channel in the DB.

Every channel has its own timeline, stored as contiguous ``schedule_items`` that
cover at least the next hours. A timeline always continues from where its last
item ended, never from the time of a request, so a channel keeps its pace with
nobody watching and while the backend is down.
"""
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timeutils import utcnow
from app.models.channel_state import ChannelState
from app.models.episode import Episode
from app.models.schedule import STATUS_SCHEDULED, STATUS_SKIPPED, ScheduleItem
from app.models.series import Series
from app.services.media_paths import FileCheck, check_file
from app.services.programmer import ChannelProgrammer, playable_episodes

# Fallback used only if an episode has no duration from ffprobe.
DEFAULT_DURATION_SECONDS = 1800.0

SCHEDULE_HORIZON_HOURS = 24

# Safety cap on how many items a single fill may create, to avoid a runaway
# loop when the library only contains very short clips.
MAX_ITEMS_PER_FILL = 5000

# Aired items are kept for a while; older cycles are not needed for anything.
HISTORY = timedelta(days=2)

# Attempts when another request changes the same schedule at the same time.
MAX_ATTEMPTS = 3


def _duration(episode: Episode) -> timedelta:
    seconds = episode.duration_seconds
    if not seconds or seconds <= 0:
        seconds = DEFAULT_DURATION_SECONDS
    return timedelta(seconds=seconds)


class SchedulerService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------- Queries -------------------------
    def _last_item(self, series_id: int) -> ScheduleItem | None:
        return self.db.scalar(
            select(ScheduleItem)
            .where(ScheduleItem.series_id == series_id)
            .order_by(ScheduleItem.sequence.desc())
            .limit(1)
        )

    def current_item(self, series_id: int, now: datetime | None = None) -> ScheduleItem | None:
        now = now or utcnow()
        return self.db.scalar(
            select(ScheduleItem)
            .where(
                ScheduleItem.series_id == series_id,
                ScheduleItem.start_time <= now,
                ScheduleItem.end_time > now,
            )
            .order_by(ScheduleItem.sequence.desc())
            .limit(1)
        )

    def next_item(self, series_id: int, now: datetime | None = None) -> ScheduleItem | None:
        now = now or utcnow()
        return self.db.scalar(
            select(ScheduleItem)
            .where(ScheduleItem.series_id == series_id, ScheduleItem.start_time > now)
            .order_by(ScheduleItem.sequence.asc())
            .limit(1)
        )

    def upcoming(
        self, series_id: int, now: datetime | None = None, limit: int = 20
    ) -> list[ScheduleItem]:
        now = now or utcnow()
        return list(
            self.db.scalars(
                select(ScheduleItem)
                .where(ScheduleItem.series_id == series_id, ScheduleItem.end_time > now)
                .order_by(ScheduleItem.sequence.asc())
                .limit(limit)
            )
        )

    # ------------------------- Changes -------------------------
    def ensure_schedule(
        self,
        series: Series,
        hours: int = SCHEDULE_HORIZON_HOURS,
        now: datetime | None = None,
        max_items: int = MAX_ITEMS_PER_FILL,
    ) -> int:
        """Fill the channel's schedule so it covers at least ``hours`` from ``now``.

        Returns the number of schedule items created.
        """
        now = now or utcnow()
        return self._retrying(lambda: self._fill(series, now, hours, max_items))

    def recompose(self, series: Series, now: datetime | None = None) -> None:
        """Rebuild the channel's future after its library changed.

        The program on air keeps its slot unless it can no longer be played. Commits
        the pending changes of the session along with the new schedule.

        Call ``ensure_schedule`` before changing the library, so that the past is
        always worked out with the library that was in place back then.
        """
        now = now or utcnow()
        self.db.commit()
        self._retrying(lambda: self._rebuild(series, now, skip=False))

    def skip_current(self, series: Series, now: datetime | None = None) -> ScheduleItem | None:
        """Skip the program on air on this channel, for everyone watching it."""
        now = now or utcnow()
        self.ensure_schedule(series, now=now)
        self._retrying(lambda: self._rebuild(series, now, skip=True))
        return self.resolve_current(series, now)

    def resolve_current(
        self, series: Series, now: datetime | None = None
    ) -> ScheduleItem | None:
        """What is on air, making sure its file still exists.

        A file the server confirms to be gone is marked unavailable and only this
        channel moves on. ``None`` means the channel has nothing to play.
        """
        now = now or utcnow()
        self.ensure_schedule(series, now=now)
        for _ in range(MAX_ATTEMPTS):
            item = self.current_item(series.id, now)
            if item is None:
                return None
            episode = item.episode
            if episode.enabled and episode.available:
                if check_file(episode.file_path) is not FileCheck.MISSING:
                    return item
                self._mark_missing(series, episode)
            self.recompose(series, now)
        return None

    # ------------------------- Internals -------------------------
    def _retrying(self, operation: Callable[[], int]) -> int:
        """Run and commit; start over if another request changed the same schedule."""
        for attempt in range(MAX_ATTEMPTS):
            try:
                result = operation()
                self.db.commit()
                return result
            except IntegrityError:
                self.db.rollback()
                if attempt == MAX_ATTEMPTS - 1:
                    raise
        return 0

    def _mark_missing(self, series: Series, missing: Episode) -> None:
        missing.available = False
        for episode in playable_episodes(self.db, series.id):
            if check_file(episode.file_path) is FileCheck.MISSING:
                episode.available = False

    def _state(self, series: Series, now: datetime, create: bool) -> ChannelState | None:
        # The row lock serializes changes to the same channel on PostgreSQL.
        state = self.db.scalar(
            select(ChannelState).where(ChannelState.series_id == series.id).with_for_update()
        )
        if state is None and create:
            state = ChannelState(
                series_id=series.id, seed=secrets.token_hex(16), created_at=now
            )
            self.db.add(state)
            self.db.flush()
        return state

    def _rebuild(self, series: Series, now: datetime, skip: bool) -> int:
        self._state(series, now, create=False)
        current = self.current_item(series.id, now)
        if current is not None:
            episode = current.episode
            if skip or not (episode.enabled and episode.available):
                current.end_time = now
                current.status = STATUS_SKIPPED
        self.db.execute(
            delete(ScheduleItem).where(
                ScheduleItem.series_id == series.id, ScheduleItem.start_time > now
            )
        )
        self.db.flush()
        return self._fill(series, now, SCHEDULE_HORIZON_HOURS, MAX_ITEMS_PER_FILL)

    def _fill(self, series: Series, now: datetime, hours: int, max_items: int) -> int:
        horizon = now + timedelta(hours=hours)
        last = self._last_item(series.id)
        if last is not None and last.end_time >= horizon:
            return 0

        episodes = playable_episodes(self.db, series.id)
        if not episodes:
            return 0
        state = self._state(series, now, create=True)
        assert state is not None
        # Read again: another request may have filled it while we waited for the lock.
        last = self._last_item(series.id)

        programmer = ChannelProgrammer(series, state.seed, episodes)
        total = sum((_duration(e) for e in episodes), timedelta())

        previous: Episode | None = None
        played: set[int] = set()
        cycle, sequence, cursor = 0, 0, now
        if last is not None:
            previous, cycle, cursor = last.episode, last.cycle, last.end_time
            sequence = last.sequence + 1
            played = self._played_in_cycle(series.id, cycle)

        pending: list[ScheduleItem] = []
        upcoming = 0
        while cursor < horizon and upcoming < max_items:
            if previous is None:
                episode = programmer.first()
            else:
                # Nobody asked for a while: whole cycles can be skipped at once, since
                # they all take the same time.
                whole = (now - cursor) // total if cursor < now else 0
                if whole > 0 and (
                    not programmer.shuffled or programmer.is_cycle_complete(played)
                ):
                    cursor += whole * total
                    cycle += whole
                    if programmer.shuffled and len(episodes) > 2:
                        previous = programmer.order(cycle)[-1]
                    continue
                episode, next_cycle = programmer.next(previous, cycle, played)
                if next_cycle != cycle:
                    cycle, played = next_cycle, set()
                    if cursor <= now:
                        pending.clear()  # an already finished cycle is of no use

            end = cursor + _duration(episode)
            pending.append(
                ScheduleItem(
                    series_id=series.id,
                    episode_id=episode.id,
                    sequence=sequence,
                    cycle=cycle,
                    start_time=cursor,
                    end_time=end,
                    status=STATUS_SCHEDULED,
                )
            )
            played.add(episode.id)
            previous = episode
            sequence += 1
            cursor = end
            if end > now:
                upcoming += 1

        self.db.add_all(pending)
        self.db.flush()
        self._prune(series.id, now)
        return len(pending)

    def _played_in_cycle(self, series_id: int, cycle: int) -> set[int]:
        return set(
            self.db.scalars(
                select(ScheduleItem.episode_id).where(
                    ScheduleItem.series_id == series_id, ScheduleItem.cycle == cycle
                )
            )
        )

    def _prune(self, series_id: int, now: datetime) -> None:
        current_cycle = self.db.scalar(
            select(func.min(ScheduleItem.cycle)).where(
                ScheduleItem.series_id == series_id, ScheduleItem.end_time > now
            )
        )
        if current_cycle is None:
            return
        self.db.execute(
            delete(ScheduleItem).where(
                ScheduleItem.series_id == series_id,
                ScheduleItem.cycle < current_cycle,
                ScheduleItem.end_time < now - HISTORY,
            )
        )
