from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base
from app.models.channel_state import ChannelState
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import CONTENT_DOCUMENTARY, CONTENT_SERIES, Series
from app.services.scheduler import SchedulerService

FIXED_NOW = datetime(2026, 1, 1, 20, 0, 0)
HOUR = timedelta(hours=1)


def _channel(
    db: Session,
    slug: str,
    episodes: int = 5,
    duration: float = 3600.0,
    content_type: str = CONTENT_SERIES,
    seed: str | None = None,
) -> Series:
    series = Series(name=slug.title(), slug=slug, enabled=True, content_type=content_type)
    db.add(series)
    db.flush()
    for n in range(1, episodes + 1):
        db.add(
            Episode(
                series_id=series.id,
                season_number=1,
                episode_number=n,
                title=f"S01E{n:02d}",
                file_path=f"{slug}/season_01/S01E{n:02d}.mp4",
                duration_seconds=duration,
            )
        )
    if seed is not None:
        db.add(ChannelState(series_id=series.id, seed=seed, created_at=FIXED_NOW))
    db.commit()
    return series


def _items(db: Session, series: Series) -> list[ScheduleItem]:
    return list(
        db.scalars(
            select(ScheduleItem)
            .where(ScheduleItem.series_id == series.id)
            .order_by(ScheduleItem.sequence)
        )
    )


def _timeline(db: Session, series: Series) -> list[tuple[int, datetime]]:
    return [(i.episode_id, i.start_time) for i in _items(db, series)]


def _numbers(db: Session, series: Series) -> list[int]:
    return [i.episode.episode_number for i in _items(db, series)]


def test_fills_at_least_24_hours(db_session: Session) -> None:
    series = _channel(db_session, "aaa")
    SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW)

    items = _items(db_session, series)
    assert items[0].start_time == FIXED_NOW
    assert items[-1].end_time >= FIXED_NOW + timedelta(hours=24)


def test_items_are_contiguous_and_use_real_durations(db_session: Session) -> None:
    series = _channel(db_session, "aaa", duration=1234.5)
    SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW)

    items = _items(db_session, series)
    for previous, current in zip(items, items[1:]):
        assert current.start_time == previous.end_time
    for item in items:
        assert (item.end_time - item.start_time).total_seconds() == 1234.5


def test_ensure_is_idempotent_for_same_now(db_session: Session) -> None:
    series = _channel(db_session, "aaa")
    service = SchedulerService(db_session)

    service.ensure_schedule(series, now=FIXED_NOW)
    before = _timeline(db_session, series)

    assert service.ensure_schedule(series, now=FIXED_NOW) == 0
    assert _timeline(db_session, series) == before


def test_extends_when_time_advances(db_session: Session) -> None:
    series = _channel(db_session, "aaa")
    service = SchedulerService(db_session)
    later = FIXED_NOW + 5 * HOUR

    service.ensure_schedule(series, now=FIXED_NOW)
    service.ensure_schedule(series, now=later)

    assert _items(db_session, series)[-1].end_time >= later + timedelta(hours=24)


def test_empty_channel_creates_nothing(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=0)

    assert SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW) == 0
    assert _items(db_session, series) == []
    assert db_session.scalar(select(func.count()).select_from(ChannelState)) == 0


def test_channels_have_independent_schedules(db_session: Session) -> None:
    a = _channel(db_session, "aaa", duration=3600.0)
    b = _channel(db_session, "bbb", duration=1500.0)
    service = SchedulerService(db_session)
    service.ensure_schedule(a, now=FIXED_NOW)
    service.ensure_schedule(b, now=FIXED_NOW + timedelta(minutes=7))

    for series in (a, b):
        assert {i.episode.series_id for i in _items(db_session, series)} == {series.id}

    before = _timeline(db_session, b)
    moment = FIXED_NOW + timedelta(minutes=30)
    service.skip_current(a, now=moment)

    assert _timeline(db_session, b) == before
    assert service.current_item(a.id, moment).start_time == moment


def test_starting_episode_is_drawn_once_and_saved(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=50)
    SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW)
    first = _items(db_session, series)[0].episode_id
    seed = db_session.get(ChannelState, series.id).seed

    for minutes in range(0, 50, 10):
        moment = FIXED_NOW + timedelta(minutes=minutes)
        item = SchedulerService(db_session).resolve_current(series, moment)
        assert item.episode_id == first
        assert item.start_time == FIXED_NOW
    assert db_session.get(ChannelState, series.id).seed == seed


def test_different_channels_start_at_different_episodes(db_session: Session) -> None:
    starts = set()
    for n in range(12):
        series = _channel(db_session, f"channel-{n}", episodes=50)
        SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW)
        starts.add(_numbers(db_session, series)[0])
    assert len(starts) > 1


def test_current_next_and_offset_at_simulated_times(db_session: Session) -> None:
    series = _channel(db_session, "aaa")
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    items = _items(db_session, series)

    moment = FIXED_NOW + timedelta(minutes=90)
    current = service.current_item(series.id, moment)

    assert current.id == items[1].id
    assert moment - current.start_time == timedelta(minutes=30)
    assert service.next_item(series.id, moment).id == items[2].id
    # The exact boundary already belongs to the next program.
    assert service.current_item(series.id, FIXED_NOW + HOUR).id == items[1].id


def test_series_plays_in_order_and_wraps(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=4)
    SchedulerService(db_session).ensure_schedule(series, now=FIXED_NOW)

    numbers = _numbers(db_session, series)

    assert len(numbers) >= 24
    assert all(b == a % 4 + 1 for a, b in zip(numbers, numbers[1:]))


@pytest.mark.parametrize("content_type", [CONTENT_SERIES, CONTENT_DOCUMENTARY])
@pytest.mark.parametrize("episodes", [1, 2, 3, 7])
def test_channel_keeps_its_pace_with_nobody_watching(
    db_session: Session, content_type: str, episodes: int
) -> None:
    """A long absence ends exactly where an uninterrupted audience would be."""
    watched = _channel(
        db_session, "watched", episodes, 2000.0, content_type=content_type, seed="s"
    )
    SchedulerService(db_session).ensure_schedule(watched, now=FIXED_NOW)

    alone_db = _clone(db_session)
    alone = alone_db.scalar(select(Series).where(Series.slug == "watched"))

    for hours in range(0, 24 * 20, 11):
        SchedulerService(db_session).ensure_schedule(watched, now=FIXED_NOW + hours * HOUR)

    for moment in (
        FIXED_NOW + timedelta(days=20, minutes=13),
        FIXED_NOW + timedelta(days=20, hours=9),
    ):
        seen = SchedulerService(db_session).resolve_current(watched, moment)
        missed = SchedulerService(alone_db).resolve_current(alone, moment)
        assert (missed.episode_id, missed.start_time, missed.cycle) == (
            seen.episode_id,
            seen.start_time,
            seen.cycle,
        )
    alone_db.close()


def _clone(db: Session) -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with engine.begin() as target:
        for table in Base.metadata.sorted_tables:
            rows = [dict(row._mapping) for row in db.execute(select(table))]
            if rows:
                target.execute(table.insert(), rows)
    return Session(engine, autoflush=False)


def test_schedule_survives_backend_restart(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'tv.db').as_posix()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        series = _channel(db, "aaa", episodes=30, duration=1300.0)
        series_id = series.id
        SchedulerService(db).ensure_schedule(series, now=FIXED_NOW)
        expected = {
            hours: SchedulerService(db).current_item(series_id, FIXED_NOW + hours * HOUR)
            for hours in (1, 5, 20)
        }
        expected = {h: (i.episode_id, i.start_time) for h, i in expected.items()}
    engine.dispose()

    for hours, program in expected.items():
        engine = create_engine(url)  # a new process
        with Session(engine, autoflush=False) as db:
            item = SchedulerService(db).resolve_current(
                db.get(Series, series_id), FIXED_NOW + hours * HOUR
            )
            assert (item.episode_id, item.start_time) == program
        engine.dispose()


def test_long_absence_does_not_pile_up_rows(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=10, duration=600.0)
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    service.ensure_schedule(series, now=FIXED_NOW + timedelta(days=3650))

    assert len(_items(db_session, series)) < 500


def test_documentaries_do_not_repeat_before_completing_the_cycle(db_session: Session) -> None:
    series = _channel(db_session, "docs", 6, content_type=CONTENT_DOCUMENTARY)
    service = SchedulerService(db_session)
    # Fills at different moments must not restart the shuffle.
    for hours in (0, 3, 10, 22, 40):
        service.ensure_schedule(series, now=FIXED_NOW + hours * HOUR)

    cycles: dict[int, list[int]] = {}
    for item in _items(db_session, series):
        cycles.setdefault(item.cycle, []).append(item.episode_id)

    assert len(cycles) > 5
    for cycle, ids in list(cycles.items())[:-1]:
        assert sorted(ids) == sorted(set(ids)), f"cycle {cycle} repeats"
        assert len(ids) == 6


def test_documentary_cycle_survives_library_changes(db_session: Session) -> None:
    series = _channel(db_session, "docs", 6, content_type=CONTENT_DOCUMENTARY)
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    moment = FIXED_NOW + timedelta(hours=2, minutes=30)
    aired = [i.episode_id for i in _items(db_session, series) if i.start_time <= moment]

    db_session.add(
        Episode(
            series_id=series.id,
            season_number=1,
            episode_number=7,
            file_path="docs/new.mp4",
            duration_seconds=3600.0,
        )
    )
    service.recompose(series, now=moment)

    cycle = [i.episode_id for i in _items(db_session, series) if i.cycle == 0]
    assert cycle[:3] == aired
    assert len(cycle) == len(set(cycle)) == 7


def test_skip_moves_only_to_the_next_episode(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=5)
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    first = _numbers(db_session, series)[0]
    moment = FIXED_NOW + timedelta(minutes=10)

    current = service.skip_current(series, now=moment)
    again = service.skip_current(series, now=moment)  # same instant

    assert current.start_time == again.start_time == moment
    assert again.episode.episode_number == (first + 1) % 5 + 1
    items = [i for i in _items(db_session, series) if i.end_time > moment]
    for previous, item in zip(items, items[1:]):
        assert item.start_time == previous.end_time


def test_disabling_an_upcoming_episode_keeps_the_current_program(db_session: Session) -> None:
    a, b = _channel(db_session, "aaa"), _channel(db_session, "bbb")
    service = SchedulerService(db_session)
    for series in (a, b):
        service.ensure_schedule(series, now=FIXED_NOW)
    other = _timeline(db_session, b)
    moment = FIXED_NOW + timedelta(minutes=20)
    current, upcoming = _items(db_session, a)[:2]
    removed = upcoming.episode_id

    upcoming.episode.enabled = False
    service.recompose(a, now=moment)

    assert service.current_item(a.id, moment).id == current.id
    assert current.end_time == FIXED_NOW + HOUR
    assert removed not in [i.episode_id for i in _items(db_session, a)]
    assert _timeline(db_session, b) == other


def test_disabling_the_current_episode_moves_the_channel_on(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=5)
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    current = _items(db_session, series)[0]
    number = current.episode.episode_number
    moment = FIXED_NOW + timedelta(minutes=20)

    current.episode.enabled = False
    service.recompose(series, now=moment)

    item = service.current_item(series.id, moment)
    assert item.start_time == moment
    assert item.episode.episode_number == number % 5 + 1


def test_library_change_after_a_long_absence_does_not_restart(db_session: Session) -> None:
    series = _channel(db_session, "aaa", episodes=5)
    service = SchedulerService(db_session)
    service.ensure_schedule(series, now=FIXED_NOW)
    moment = FIXED_NOW + timedelta(days=9, minutes=25)
    service.ensure_schedule(series, now=moment)
    current = service.current_item(series.id, moment)
    program = (current.episode_id, current.start_time)

    db_session.add(
        Episode(
            series_id=series.id,
            season_number=2,
            episode_number=1,
            file_path="aaa/season_02/a.mp4",
            duration_seconds=3600.0,
        )
    )
    service.recompose(series, now=moment)

    current = service.current_item(series.id, moment)
    assert (current.episode_id, current.start_time) == program
    assert (moment - current.start_time) == timedelta(minutes=25)


def _library_on_disk(db: Session, root: Path, *channels: Series) -> None:
    for series in channels:
        for episode in db.scalars(select(Episode).where(Episode.series_id == series.id)):
            path = root / episode.file_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"\x00")


def test_missing_current_file_advances_only_that_channel(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = _channel(db_session, "aaa"), _channel(db_session, "bbb")
    monkeypatch.setattr(settings, "media_root", str(tmp_path))
    _library_on_disk(db_session, tmp_path, a, b)
    service = SchedulerService(db_session)
    for series in (a, b):
        service.ensure_schedule(series, now=FIXED_NOW)
    other = _timeline(db_session, b)
    moment = FIXED_NOW + timedelta(minutes=10)
    broken = service.resolve_current(a, moment).episode
    (tmp_path / broken.file_path).unlink()

    item = service.resolve_current(a, moment)

    assert item.episode_id != broken.id
    assert item.start_time == moment
    assert broken.available is False
    assert broken.enabled is True
    assert broken.id not in [i.episode_id for i in _items(db_session, a) if i.end_time > moment]
    assert _timeline(db_session, b) == other


def test_no_file_left_returns_none_and_keeps_the_records(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    series = _channel(db_session, "aaa")
    (tmp_path / "another-folder").mkdir()
    monkeypatch.setattr(settings, "media_root", str(tmp_path))

    assert SchedulerService(db_session).resolve_current(series, FIXED_NOW) is None
    assert series.enabled is True
    assert len(list(db_session.scalars(select(Episode)))) == 5


@pytest.mark.parametrize("state", ["missing", "empty"])
def test_failed_mount_is_not_taken_as_removed_files(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    series = _channel(db_session, "aaa")
    root = tmp_path / "media"
    if state == "empty":
        root.mkdir()
    monkeypatch.setattr(settings, "media_root", str(root))

    assert SchedulerService(db_session).resolve_current(series, FIXED_NOW) is not None
    assert all(db_session.scalars(select(Episode.available)))
