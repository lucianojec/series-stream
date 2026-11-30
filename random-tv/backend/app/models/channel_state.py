from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ChannelState(Base):
    """Persistent draw of a channel.

    The seed is drawn once, when the channel first has something to play. The
    starting episode and every documentary shuffle derive from it, so nothing is
    drawn again on later requests or restarts.
    """

    __tablename__ = "channel_states"

    series_id: Mapped[int] = mapped_column(
        ForeignKey("series.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    seed: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
