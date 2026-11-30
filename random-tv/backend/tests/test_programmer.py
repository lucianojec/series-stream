from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.series import CONTENT_DOCUMENTARY, CONTENT_SERIES, Series
from app.services.programmer import ChannelProgrammer, playable_episodes


def _series(db: Session, slug: str, content_type: str = CONTENT_SERIES) -> Series:
    series = Series(name=slug.title(), slug=slug, enabled=True, content_type=content_type)
    db.add(series)
    db.flush()
    return series


def _episode(db: Session, series: Series, season: int, number: int, **fields) -> Episode:
    episode = Episode(
        series_id=series.id,
        season_number=season,
        episode_number=number,
        title=f"S{season:02d}E{number:02d}",
        file_path=f"{series.slug}/season_{season:02d}/S{season:02d}E{number:02d}.mp4",
        duration_seconds=1200.0,
        **fields,
    )
    db.add(episode)
    db.flush()
    return episode


def _programmer(db: Session, series: Series, seed: str = "seed") -> ChannelProgrammer:
    return ChannelProgrammer(series, seed, playable_episodes(db, series.id))


def _play(programmer: ChannelProgrammer, amount: int) -> list[Episode]:
    """Simulate ``amount`` picks from the start of the channel."""
    episode, cycle = programmer.first(), 0
    played = {episode.id}
    result = [episode]
    while len(result) < amount:
        episode, next_cycle = programmer.next(episode, cycle, played)
        if next_cycle != cycle:
            cycle, played = next_cycle, set()
        played.add(episode.id)
        result.append(episode)
    return result


def test_only_enabled_and_available_episodes_of_the_channel(db_session: Session) -> None:
    series = _series(db_session, "friends")
    other = _series(db_session, "other")
    good = _episode(db_session, series, 1, 1)
    _episode(db_session, series, 1, 2, enabled=False)
    _episode(db_session, series, 1, 3, available=False)
    _episode(db_session, other, 1, 1)

    assert playable_episodes(db_session, series.id) == [good]
    assert {e.id for e in _play(_programmer(db_session, series), 10)} == {good.id}


def test_series_starts_anywhere_and_follows_season_then_episode(db_session: Session) -> None:
    series = _series(db_session, "solo")
    for season, number in [(2, 1), (1, 2), (1, 1), (2, 2)]:
        _episode(db_session, series, season, number)
    order = [(1, 1), (1, 2), (2, 1), (2, 2)]

    starts = set()
    for seed in range(40):
        picks = [
            (e.season_number, e.episode_number)
            for e in _play(_programmer(db_session, series, str(seed)), 9)
        ]
        first = order.index(picks[0])
        # In order from the starting point, wrapping back to the first episode.
        assert picks == [order[(first + i) % 4] for i in range(9)]
        starts.add(picks[0])
    assert starts == set(order)


def test_first_episode_depends_only_on_the_seed(db_session: Session) -> None:
    series = _series(db_session, "solo")
    for number in range(1, 30):
        _episode(db_session, series, 1, number)

    picks = {_programmer(db_session, series, "same-seed").first().id for _ in range(5)}

    assert len(picks) == 1


def test_documentaries_do_not_repeat_within_a_cycle(db_session: Session) -> None:
    series = _series(db_session, "docs", CONTENT_DOCUMENTARY)
    ids = {_episode(db_session, series, 1, number).id for number in range(1, 8)}

    for seed in range(20):
        picks = [e.id for e in _play(_programmer(db_session, series, str(seed)), 35)]
        cycles = [picks[i : i + 7] for i in range(0, 35, 7)]
        for cycle in cycles:
            assert set(cycle) == ids
        # The shuffle changes from one cycle to the next.
        assert len({tuple(cycle) for cycle in cycles}) > 1
        # And nothing plays twice in a row, not even between cycles.
        assert all(a != b for a, b in zip(picks, picks[1:]))


def test_two_documentaries_alternate(db_session: Session) -> None:
    series = _series(db_session, "docs", CONTENT_DOCUMENTARY)
    _episode(db_session, series, 1, 1)
    _episode(db_session, series, 1, 2)

    picks = [e.id for e in _play(_programmer(db_session, series), 8)]

    assert all(a != b for a, b in zip(picks, picks[1:]))


def test_new_documentary_does_not_reorder_the_others(db_session: Session) -> None:
    series = _series(db_session, "docs", CONTENT_DOCUMENTARY)
    for number in range(1, 6):
        _episode(db_session, series, 1, number)
    before = [e.id for e in _programmer(db_session, series).order(3)]
    added = _episode(db_session, series, 1, 6)

    after = [e.id for e in _programmer(db_session, series).order(3)]

    assert [i for i in after if i != added.id] == before
