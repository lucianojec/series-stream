"""Seed the initial admin user and the schedule of every channel.

Run once at startup (after migrations). Idempotent: it does nothing if a user
with ADMIN_USERNAME already exists, and schedules are only extended.
"""
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.series import Series
from app.models.user import User, UserRole
from app.services.scheduler import SchedulerService


def seed_admin() -> None:
    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.username == settings.admin_username))
        if existing is not None:
            print(f"[seed] admin user '{settings.admin_username}' already exists")
            return

        admin = User(
            username=settings.admin_username,
            password_hash=hash_password(settings.admin_password),
            role=UserRole.ADMIN,
            active=True,
        )
        db.add(admin)
        db.commit()
        print(f"[seed] created admin user '{settings.admin_username}'")
    finally:
        db.close()


def seed_schedules() -> None:
    """Start the clock of channels that have videos but no schedule yet."""
    db = SessionLocal()
    try:
        scheduler = SchedulerService(db)
        for series in db.scalars(select(Series)).all():
            scheduler.ensure_schedule(series)
    finally:
        db.close()


if __name__ == "__main__":
    seed_admin()
    seed_schedules()
