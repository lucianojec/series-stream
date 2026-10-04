from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.services.scheduler import SchedulerService

FIXED_NOW = datetime(2026, 1, 1, 20, 0, 0)


def _series(db: Session, slug: str, weight: int = 1) -> Series:
    series = Series(name=slug.title(), slug=slug, enabled=True, weight=weight)
    db.add(series)
    db.flush()
    return series


def _episode(db: Session, series: Series, number: int, duration: float) -> Episode:
    episode = Episode(
        series_id=series.id,
        season_number=1,
        episode_number=number,
        title=f"S01E{number:02d}",
        file_path=f"{series.slug}/season_01/S01E{number:02d}.mp4",
        duration_seconds=duration,
        enabled=True,
    )
    db.add(episode)
    db.flush()
    return episode


def _library(db: Session) -> None:
    a = _series(db, "aaa")
    b = _series(db, "bbb")
    for n in range(1, 5):
        _episode(db, a, n, duration=3600.0)
        _episode(db, b, n, duration=3600.0)
    db.commit()


def _ordered_items(db: Session) -> list[ScheduleItem]:
    return list(db.scalars(select(ScheduleItem).order_by(ScheduleItem.start_time.asc())))


def test_fills_at_least_24_hours(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session)

    service.ensure_schedule(hours=24, now=FIXED_NOW)

    items = _ordered_items(db_session)
    assert items[0].start_time == FIXED_NOW
    assert max(item.end_time for item in items) >= FIXED_NOW + timedelta(hours=24)


def test_items_are_contiguous_and_use_real_durations(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session)

    service.ensure_schedule(hours=24, now=FIXED_NOW)

    items = _ordered_items(db_session)
    for previous, current in zip(items, items[1:]):
        assert current.start_time == previous.end_time
    for item in items:
        episode = db_session.get(Episode, item.episode_id)
        assert (item.end_time - item.start_time).total_seconds() == episode.duration_seconds


def test_ensure_is_idempotent_for_same_now(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session)

    service.ensure_schedule(hours=24, now=FIXED_NOW)
    count_before = db_session.scalar(select(func.count()).select_from(ScheduleItem))
    created = service.ensure_schedule(hours=24, now=FIXED_NOW)
    count_after = db_session.scalar(select(func.count()).select_from(ScheduleItem))

    assert created == 0
    assert count_before == count_after


def test_extends_when_time_advances(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session)

    service.ensure_schedule(hours=24, now=FIXED_NOW)
    later = FIXED_NOW + timedelta(hours=5)
    service.ensure_schedule(hours=24, now=later)

    items = _ordered_items(db_session)
    assert max(item.end_time for item in items) >= later + timedelta(hours=24)


def test_round_robin_blocks_by_series(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session, block_size=2)

    service.ensure_schedule(hours=8, now=FIXED_NOW)

    items = _ordered_items(db_session)[:8]
    series_by_episode = {
        e.id: e.series_id for e in db_session.scalars(select(Episode))
    }
    series_sequence = [series_by_episode[item.episode_id] for item in items]
    a_id, b_id = series_sequence[0], None
    for series_id in series_sequence:
        if series_id != a_id:
            b_id = series_id
            break
    assert b_id is not None
    assert series_sequence == [a_id, a_id, b_id, b_id, a_id, a_id, b_id, b_id]


def test_current_and_next_item(db_session: Session) -> None:
    _library(db_session)
    service = SchedulerService(db_session)
    service.ensure_schedule(hours=24, now=FIXED_NOW)

    probe = FIXED_NOW + timedelta(minutes=90)
    current = service.current_item(now=probe)
    nxt = service.next_item(now=probe)

    assert current is not None
    assert current.start_time <= probe < current.end_time
    assert nxt is not None
    assert nxt.start_time >= current.end_time


def test_empty_library_creates_nothing(db_session: Session) -> None:
    service = SchedulerService(db_session)
    created = service.ensure_schedule(hours=24, now=FIXED_NOW)
    assert created == 0
    assert db_session.scalar(select(func.count()).select_from(ScheduleItem)) == 0
