"""SequentialProgrammer: build the linear channel as round-robin blocks.

Rules:
    1. only enabled series and enabled episodes take part;
    2. each series plays its episodes in order (season, then episode);
    3. a "block" is N consecutive episodes of the same series;
    4. after a block, move on to the next series (round-robin) and play its
       block, and so on;
    5. when a series reaches its last episode it wraps back to the first.

Example with N=4 and three series (A, B, C):
    A1 A2 A3 A4  B1 B2 B3 B4  C1 C2 C3 C4  A5 A6 A7 A8  B5 B6 B7 B8 ...

The whole position is reconstructed from the existing schedule so that
successive fills (and skips) keep the sequence going without gaps.
"""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series


class SequentialProgrammer:
    def __init__(self, db: Session, block_size: int | None = None) -> None:
        self.db = db
        size = block_size if block_size is not None else settings.episodes_per_block
        self.block_size = max(1, size)
        self._series_order: list[int] = []
        self._episodes: dict[int, list[Episode]] = {}
        self._play_count: dict[int, int] = defaultdict(int)
        self._series_index = 0
        self._block_count = 0
        self._loaded = False

    def _load_library(self) -> None:
        stmt = (
            select(Episode)
            .join(Series)
            .where(Episode.enabled.is_(True), Series.enabled.is_(True))
            .options(selectinload(Episode.series))
            .order_by(
                Series.id,
                Episode.season_number,
                Episode.episode_number,
                Episode.id,
            )
        )
        episodes: dict[int, list[Episode]] = defaultdict(list)
        for episode in self.db.scalars(stmt):
            episodes[episode.series_id].append(episode)
        self._episodes = dict(episodes)
        self._series_order = sorted(episodes.keys())
        self._loaded = True

    def prime(self) -> None:
        """Reconstruct the round-robin position from the existing schedule."""
        self._load_library()
        self._play_count = defaultdict(int)
        self._series_index = 0
        self._block_count = 0
        if not self._series_order:
            return

        counts = self.db.execute(
            select(Episode.series_id, func.count())
            .join(ScheduleItem, ScheduleItem.episode_id == Episode.id)
            .group_by(Episode.series_id)
        )
        for series_id, count in counts:
            self._play_count[series_id] = count

        last_series_id = self.db.scalar(
            select(Episode.series_id)
            .join(ScheduleItem, ScheduleItem.episode_id == Episode.id)
            .order_by(ScheduleItem.start_time.desc())
            .limit(1)
        )
        if last_series_id is None or last_series_id not in self._series_order:
            return

        trailing = self._trailing_run(last_series_id)
        position = self._series_order.index(last_series_id)
        if trailing >= self.block_size:
            self._series_index = (position + 1) % len(self._series_order)
            self._block_count = 0
        else:
            self._series_index = position
            self._block_count = trailing

    def _trailing_run(self, series_id: int) -> int:
        """Count how many of the most recent items belong to ``series_id``."""
        rows = self.db.execute(
            select(Episode.series_id)
            .join(ScheduleItem, ScheduleItem.episode_id == Episode.id)
            .order_by(ScheduleItem.start_time.desc())
            .limit(self.block_size)
        )
        run = 0
        for (series,) in rows:
            if series != series_id:
                break
            run += 1
        return run

    def pick_next(self) -> Episode | None:
        """Return the next episode in the sequence, or ``None`` if empty."""
        if not self._loaded:
            self._load_library()
        if not self._series_order:
            return None

        episodes: list[Episode] = []
        for _ in range(len(self._series_order)):
            series_id = self._series_order[self._series_index]
            episodes = self._episodes.get(series_id, [])
            if episodes:
                break
            self._advance_series()
        else:
            return None

        cursor = self._play_count[series_id] % len(episodes)
        episode = episodes[cursor]
        self._play_count[series_id] += 1
        self._block_count += 1
        if self._block_count >= self.block_size:
            self._advance_series()
        return episode

    def _advance_series(self) -> None:
        self._series_index = (self._series_index + 1) % len(self._series_order)
        self._block_count = 0
