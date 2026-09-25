# Import models here so Alembic autogenerate and Base.metadata see all tables.
from app.models.episode import Episode
from app.models.schedule import ScheduleItem
from app.models.season import Season
from app.models.series import Series
from app.models.user import User, UserRole

__all__ = ["Episode", "ScheduleItem", "Season", "Series", "User", "UserRole"]
