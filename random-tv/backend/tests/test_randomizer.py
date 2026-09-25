import random

from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.series import Series
from app.services.randomizer import RandomizerService


def _series(db: Session, slug: str, enabled: bool = True, weight: int = 1) -> Series:
    series = Series(name=slug.title(), slug=slug, enabled=enabled, weight=weight)
    db.add(series)
    db.flush()
    return series


def _episode(
    db: Session,
    series: Series,
    season: int,
    number: int,
    enabled: bool = True,
    duration: float = 1200.0,
) -> Episode:
    episode = Episode(
        series_id=series.id,
        season_number=season,
        episode_number=number,
        title=f"S{season:02d}E{number:02d}",
        file_path=f"{series.slug}/season_{season:02d}/S{season:02d}E{number:02d}.mp4",
        duration_seconds=duration,
        enabled=enabled,
    )
    db.add(episode)
    db.flush()
    return episode


def test_returns_none_when_no_candidates(db_session: Session) -> None:
    service = RandomizerService(db_session, random.Random(1))
    assert service.pick_next(None, set()) is None


def test_only_enabled_series_and_episodes(db_session: Session) -> None:
    enabled_series = _series(db_session, "friends", enabled=True)
    disabled_series = _series(db_session, "disabled", enabled=False)
    good = _episode(db_session, enabled_series, 1, 1, enabled=True)
    _episode(db_session, enabled_series, 1, 2, enabled=False)  # disabled episode
    _episode(db_session, disabled_series, 1, 1, enabled=True)  # disabled series
    db_session.commit()

    service = RandomizerService(db_session, random.Random(1))
    picks = {service.pick_next(None, set()).id for _ in range(20)}

    assert picks == {good.id}


def test_no_repeat_until_all_shown_then_new_cycle(db_session: Session) -> None:
    series = _series(db_session, "solo")
    ids = {_episode(db_session, series, 1, n).id for n in range(1, 4)}
    db_session.commit()

    service = RandomizerService(db_session, random.Random(7))
    used: set[int] = set()
    first_cycle = [service.pick_next(None, used).id for _ in range(3)]

    assert set(first_cycle) == ids  # all three shown, no repeats

    # 4th pick starts a new cycle (used was cleared), so it is valid again.
    fourth = service.pick_next(None, used).id
    assert fourth in ids
    assert used == {fourth}


def test_avoids_same_series_consecutively(db_session: Session) -> None:
    a = _series(db_session, "aaa")
    b = _series(db_session, "bbb")
    for n in range(1, 4):
        _episode(db_session, a, 1, n)
        _episode(db_session, b, 1, n)
    db_session.commit()

    service = RandomizerService(db_session, random.Random(3))
    used: set[int] = set()
    sequence: list[int] = []
    previous_series: int | None = None
    for _ in range(6):
        episode = service.pick_next(previous_series, used)
        sequence.append(episode.series_id)
        previous_series = episode.series_id

    for earlier, later in zip(sequence, sequence[1:]):
        assert earlier != later


def test_weight_biases_selection(db_session: Session) -> None:
    light = _series(db_session, "light", weight=1)
    heavy = _series(db_session, "heavy", weight=10)
    _episode(db_session, light, 1, 1)
    heavy_ep = _episode(db_session, heavy, 1, 1)
    db_session.commit()

    service = RandomizerService(db_session, random.Random(42))
    heavy_hits = sum(
        1 for _ in range(500) if service.pick_next(None, set()).id == heavy_ep.id
    )

    assert heavy_hits > 350  # ~10:1 odds
