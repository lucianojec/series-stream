"""ChannelProgrammer: decides which episode a channel plays next.

Rules:
    1. only enabled and available episodes of the channel take part;
    2. a series starts at a random episode, then plays in order (season, then
       episode) and wraps back to the first one;
    3. a documentary collection plays every item once in shuffled order before
       starting a new, differently shuffled cycle.

There is no hidden state: everything derives from the channel's persisted seed
and from the item that aired last. The shuffle ranks each item by a hash of
(seed, cycle, id), so adding or removing an item never reorders the others.
"""
import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.series import CONTENT_DOCUMENTARY, Series


def playable_episodes(db: Session, series_id: int) -> list[Episode]:
    """Episodes a channel may air, in season/episode order."""
    return list(
        db.scalars(
            select(Episode)
            .where(
                Episode.series_id == series_id,
                Episode.enabled.is_(True),
                Episode.available.is_(True),
            )
            .order_by(Episode.season_number, Episode.episode_number, Episode.id)
        )
    )


def _position(episode: Episode) -> tuple[int, int, int]:
    return (episode.season_number, episode.episode_number, episode.id)


class ChannelProgrammer:
    def __init__(self, series: Series, seed: str, episodes: list[Episode]) -> None:
        self.seed = seed
        self.episodes = episodes
        self.shuffled = series.content_type == CONTENT_DOCUMENTARY

    def _rank(self, cycle: int, episode_id: int) -> str:
        # With two items the only order that never repeats back to back is alternating.
        salt = cycle if len(self.episodes) > 2 else 0
        return hashlib.sha256(f"{self.seed}:{salt}:{episode_id}".encode()).hexdigest()

    def order(self, cycle: int) -> list[Episode]:
        """The order of a whole cycle (before avoiding a back-to-back repetition)."""
        if not self.shuffled:
            return self.episodes
        return sorted(self.episodes, key=lambda e: self._rank(cycle, e.id))

    def first(self) -> Episode:
        """Random starting point, always the same for the same seed and library."""
        if self.shuffled:
            return self.order(0)[0]
        digest = hashlib.sha256(f"{self.seed}:start".encode()).hexdigest()
        return self.episodes[int(digest, 16) % len(self.episodes)]

    def is_cycle_complete(self, played: set[int]) -> bool:
        return all(e.id in played for e in self.episodes)

    def next(self, previous: Episode, cycle: int, played: set[int]) -> tuple[Episode, int]:
        """Episode after ``previous`` and its cycle.

        ``played`` holds the ids already aired in ``cycle``.
        """
        if not self.shuffled:
            for episode in self.episodes:
                if _position(episode) > _position(previous):
                    return episode, cycle
            return self.episodes[0], cycle + 1

        remaining = [e for e in self.order(cycle) if e.id not in played]
        if not remaining:
            cycle += 1
            remaining = self.order(cycle)
            # A new cycle must not open with what has just been shown.
            if len(remaining) > 1 and remaining[0].id == previous.id:
                return remaining[1], cycle
        return remaining[0], cycle
