"""The channels migration must not lose anything from an existing installation."""
from collections.abc import Generator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.series import Series
from app.services.scheduler import SchedulerService

BACKEND = Path(__file__).resolve().parent.parent

LIBRARY = ("users", "series", "seasons", "episodes")


@pytest.fixture
def config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[Config, sa.Engine], None, None]:
    url = f"sqlite:///{(tmp_path / 'tv.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    alembic_config = Config()
    alembic_config.set_main_option("script_location", str(BACKEND / "migrations"))
    engine = sa.create_engine(url)
    yield alembic_config, engine
    engine.dispose()


def _populate_old_database(engine: sa.Engine) -> None:
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO users VALUES (1, 'admin', 'hash', 'ADMIN', 1)")
        db.exec_driver_sql(
            "INSERT INTO series (id, name, slug, enabled, weight) VALUES "
            "(1, 'Todo Mundo Odeia O Chris', 'todo_mundo_odeia_o_chris', 1, 3), "
            "(2, 'Friends', 'friends', 0, 1)"
        )
        db.exec_driver_sql("INSERT INTO seasons VALUES (1, 1, 1), (2, 2, 1)")
        for series_id, slug in ((1, "todo_mundo_odeia_o_chris"), (2, "friends")):
            for n in range(1, 4):
                db.exec_driver_sql(
                    "INSERT INTO episodes (series_id, season_number, episode_number, title, "
                    "file_path, duration_seconds, enabled) VALUES (?, 1, ?, ?, ?, 1200.5, ?)",
                    (series_id, n, f"Ep {n}", f"{slug}/season_01/{n}.mkv", n != 2),
                )
        db.exec_driver_sql(
            "INSERT INTO schedule_items (episode_id, start_time, end_time, status) VALUES "
            "(1, '2026-01-01 00:00:00.000000', '2026-01-01 00:20:00.000000', 'scheduled')"
        )


def _dump(engine: sa.Engine, columns: dict[str, list[str]]) -> dict[str, list[tuple]]:
    with engine.connect() as db:
        return {
            table: [tuple(r) for r in db.exec_driver_sql(
                f"SELECT {', '.join(names)} FROM {table} ORDER BY id"
            )]
            for table, names in columns.items()
        }


def _columns(engine: sa.Engine) -> dict[str, list[str]]:
    inspector = sa.inspect(engine)
    return {table: [c["name"] for c in inspector.get_columns(table)] for table in LIBRARY}


def test_upgrade_and_downgrade_preserve_the_library(config: tuple[Config, sa.Engine]) -> None:
    alembic_config, engine = config
    command.upgrade(alembic_config, "0003_schedule")
    _populate_old_database(engine)
    old_columns = _columns(engine)
    before = _dump(engine, old_columns)

    command.upgrade(alembic_config, "head")

    assert _dump(engine, old_columns) == before
    with Session(engine, autoflush=False) as db:
        chris = db.scalar(sa.select(Series).where(Series.slug == "todo_mundo_odeia_o_chris"))
        assert (chris.content_type, chris.folder_path, chris.enabled) == (
            "series",
            "todo_mundo_odeia_o_chris",
            True,
        )
        assert all(db.scalars(sa.select(Episode.available)))
        assert db.scalar(sa.select(sa.func.count()).select_from(ScheduleItem)) == 0
        # The existing series goes back on air by itself.
        item = SchedulerService(db).resolve_current(chris)
        assert item is not None and item.episode.series_id == chris.id

    command.downgrade(alembic_config, "0003_schedule")
    assert _columns(engine) == old_columns
    assert _dump(engine, old_columns) == before

    command.upgrade(alembic_config, "head")
    assert _dump(engine, old_columns) == before


def test_migrations_match_the_models(config: tuple[Config, sa.Engine]) -> None:
    alembic_config, engine = config
    command.upgrade(alembic_config, "head")

    from app.core.database import Base

    inspector = sa.inspect(engine)
    for table in Base.metadata.sorted_tables:
        assert {c["name"] for c in inspector.get_columns(table.name)} == set(
            table.columns.keys()
        ), table.name
