from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.schedule import STATUS_SCHEDULED, ScheduleItem
from app.models.series import Series
from app.services.programmer import SequentialProgrammer


def _series(db: Session, slug: str, enabled: bool = True) -> Series:
    series = Series(name=slug.title(), slug=slug, enabled=enabled, weight=1)
    db.add(series)
    db.flush()
    return series


def _episode(
    db: Session,
    series: Series,
    season: int,
    number: int,
    enabled: bool = True,
) -> Episode:
    episode = Episode(
        series_id=series.id,
        season_number=season,
        episode_number=number,
        title=f"S{season:02d}E{number:02d}",
        file_path=f"{series.slug}/season_{season:02d}/S{season:02d}E{number:02d}.mp4",
        duration_seconds=1200.0,
        enabled=enabled,
    )
    db.add(episode)
    db.flush()
    return episode


def _labels(db: Session, episodes: list[Episode]) -> list[str]:
    return [f"{db.get(Series, e.series_id).slug}:{e.episode_number}" for e in episodes]


def test_returns_none_when_no_candidates(db_session: Session) -> None:
    programmer = SequentialProgrammer(db_session, block_size=4)
    assert programmer.pick_next() is None


def test_only_enabled_series_and_episodes(db_session: Session) -> None:
    enabled_series = _series(db_session, "friends", enabled=True)
    disabled_series = _series(db_session, "disabled", enabled=False)
    good = _episode(db_session, enabled_series, 1, 1, enabled=True)
    _episode(db_session, enabled_series, 1, 2, enabled=False)  # disabled episode
    _episode(db_session, disabled_series, 1, 1, enabled=True)  # disabled series
    db_session.commit()

    programmer = SequentialProgrammer(db_session, block_size=4)
    picks = {programmer.pick_next().id for _ in range(20)}

    assert picks == {good.id}


def test_round_robin_blocks(db_session: Session) -> None:
    cris = _series(db_session, "cris")
    friends = _series(db_session, "friends")
    modern = _series(db_session, "modern")
    for series in (cris, friends, modern):
        for number in range(1, 9):  # 8 episodes each, single season
            _episode(db_session, series, 1, number)
    db_session.commit()

    programmer = SequentialProgrammer(db_session, block_size=4)
    picks = [programmer.pick_next() for _ in range(24)]

    assert _labels(db_session, picks) == [
        "cris:1", "cris:2", "cris:3", "cris:4",
        "friends:1", "friends:2", "friends:3", "friends:4",
        "modern:1", "modern:2", "modern:3", "modern:4",
        "cris:5", "cris:6", "cris:7", "cris:8",
        "friends:5", "friends:6", "friends:7", "friends:8",
        "modern:5", "modern:6", "modern:7", "modern:8",
    ]


def test_episodes_follow_season_then_episode_order(db_session: Session) -> None:
    series = _series(db_session, "solo")
    _episode(db_session, series, 2, 1)
    _episode(db_session, series, 1, 2)
    _episode(db_session, series, 1, 1)
    db_session.commit()

    programmer = SequentialProgrammer(db_session, block_size=2)
    picks = [programmer.pick_next() for _ in range(3)]

    ordered = [(e.season_number, e.episode_number) for e in picks]
    assert ordered == [(1, 1), (1, 2), (2, 1)]


def test_series_wraps_after_last_episode(db_session: Session) -> None:
    series = _series(db_session, "solo")
    _episode(db_session, series, 1, 1)
    _episode(db_session, series, 1, 2)
    db_session.commit()

    programmer = SequentialProgrammer(db_session, block_size=4)
    picks = [programmer.pick_next().episode_number for _ in range(5)]

    assert picks == [1, 2, 1, 2, 1]


def test_prime_resumes_from_existing_schedule(db_session: Session) -> None:
    a = _series(db_session, "aaa")
    b = _series(db_session, "bbb")
    for number in range(1, 5):
        _episode(db_session, a, 1, number)
        _episode(db_session, b, 1, number)
    db_session.commit()

    # Pre-fill a finished block of series "aaa" (episodes 1 and 2, block_size=2).
    start = datetime(2026, 1, 1, 0, 0, 0)
    first_two = db_session.scalars(
        select(Episode)
        .where(Episode.series_id == a.id)
        .order_by(Episode.episode_number)
        .limit(2)
    ).all()
    for offset, episode in enumerate(first_two):
        db_session.add(
            ScheduleItem(
                episode_id=episode.id,
                start_time=start + timedelta(hours=offset),
                end_time=start + timedelta(hours=offset + 1),
                status=STATUS_SCHEDULED,
            )
        )
    db_session.commit()

    programmer = SequentialProgrammer(db_session, block_size=2)
    programmer.prime()
    resumed = [programmer.pick_next() for _ in range(4)]

    # The "aaa" block is complete, so it must switch to "bbb", then back to "aaa".
    assert _labels(db_session, resumed) == ["bbb:1", "bbb:2", "aaa:3", "aaa:4"]
