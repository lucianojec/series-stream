"""schedule items

Revision ID: 0003_schedule
Revises: 0002_library
Create Date: 2026-09-25

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_schedule"
down_revision: str | None = "0002_library"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.drop_table("schedule_items")
