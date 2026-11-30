"""channels: folder, content type, availability and per-channel schedule

Revision ID: 0004_channels
Revises: 0003_schedule
Create Date: 2026-11-30

The library and the users are only extended, never recreated. The old schedule
mixed every series in a single timeline and cannot represent channels, so only
``schedule_items`` is discarded; the backend generates it again.

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_channels"
down_revision: str | None = "0003_schedule"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ADD COLUMNs (no batch mode): on SQLite a batch would rebuild the tables.
    op.add_column(
        "series",
        sa.Column("content_type", sa.String(length=20), nullable=False, server_default="series"),
    )
    op.add_column(
        "series",
        sa.Column("folder_path", sa.String(length=500), nullable=False, server_default=""),
    )
    op.add_column("series", sa.Column("last_scan_at", sa.DateTime(), nullable=True))
    op.add_column("series", sa.Column("last_scan_warnings", sa.JSON(), nullable=True))
    # Until now the slug was exactly the name of the series' folder.
    op.execute("UPDATE series SET folder_path = slug")
    op.create_index("ix_series_folder_path", "series", ["folder_path"], unique=True)

    op.add_column(
        "episodes",
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        "channel_states",
        sa.Column("series_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("seed", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["series_id"], ["series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("series_id"),
    )

    op.drop_table("schedule_items")
    op.create_table(
        "schedule_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("start_time", sa.DateTime(), nullable=False),
        sa.Column("end_time", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="scheduled"),
        sa.ForeignKeyConstraint(["series_id"], ["series.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("series_id", "sequence", name="uq_schedule_series_sequence"),
    )
    op.create_index("ix_schedule_items_series_id", "schedule_items", ["series_id"])
    op.create_index("ix_schedule_items_episode_id", "schedule_items", ["episode_id"])
    op.create_index("ix_schedule_items_start_time", "schedule_items", ["start_time"])
    op.create_index("ix_schedule_items_end_time", "schedule_items", ["end_time"])


def downgrade() -> None:
    # Per-channel schedules overlap in time, so they cannot become the old single timeline.
    op.drop_table("schedule_items")
    op.create_table(
        "schedule_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.DateTime(), nullable=False),
        sa.Column("end_time", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="scheduled"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_schedule_items_episode_id", "schedule_items", ["episode_id"])
    op.create_index("ix_schedule_items_start_time", "schedule_items", ["start_time"])
    op.create_index("ix_schedule_items_end_time", "schedule_items", ["end_time"])

    op.drop_table("channel_states")
    op.drop_column("episodes", "available")
    op.drop_index("ix_series_folder_path", table_name="series")
    op.drop_column("series", "last_scan_warnings")
    op.drop_column("series", "last_scan_at")
    op.drop_column("series", "folder_path")
    op.drop_column("series", "content_type")
