"""RandomizerService: pick episodes for the linear channel.

Rules:
    1. only enabled series;
    2. only enabled episodes;
    3. do not repeat the same episode within a cycle;
    4. avoid the same series twice in a row (best effort);
    5. per-series weight influences the odds;
    6. prioritize episodes not shown yet in the current cycle;
    7. when every episode has been shown, start a new cycle.
"""
import random

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.episode import Episode
from app.models.series import Series


class RandomizerService:
    def __init__(self, db: Session, rng: random.Random | None = None) -> None:
        self.db = db
        self.rng = rng or random.Random()

    def candidates(self) -> list[Episode]:
        stmt = (
            select(Episode)
            .join(Series)
            .where(Episode.enabled.is_(True), Series.enabled.is_(True))
            .options(selectinload(Episode.series))
        )
        return list(self.db.scalars(stmt))

    def _weighted_choice(self, episodes: list[Episode]) -> Episode:
        weights = [max(1, episode.series.weight) for episode in episodes]
        return self.rng.choices(episodes, weights=weights, k=1)[0]

    def pick_next(
        self, previous_series_id: int | None, used_episode_ids: set[int]
    ) -> Episode | None:
        """Return the next episode, mutating ``used_episode_ids``.

        The set is cleared when a new cycle begins and the chosen episode id is
        added to it.
        """
        candidates = self.candidates()
        if not candidates:
            return None

        available = [ep for ep in candidates if ep.id not in used_episode_ids]
        if not available:  # rule 7: every episode shown -> new cycle
            used_episode_ids.clear()
            available = candidates

        # rule 4: avoid the same series twice in a row, unless it is the only option.
        without_previous = [ep for ep in available if ep.series_id != previous_series_id]
        pool = without_previous or available

        chosen = self._weighted_choice(pool)
        used_episode_ids.add(chosen.id)
        return chosen
