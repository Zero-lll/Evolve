"""Opt-in product metrics. No free text, vectors, voice data, or remote sinks."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.database import Base


class Metric(Base):
    __tablename__ = "evolve_events"
    __table_args__ = (Index("ix_evolve_event_subject_time", "user_id", "at"),)
    id: Mapped[str] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE")
    )
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    action: Mapped[str] = mapped_column(String(32))
    flow: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str | None] = mapped_column(String(20))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    cohort: Mapped[str] = mapped_column(String(12))


def track(db, uid, action, *, flow=None, source=None, duration=None):
    if not settings.EVOLVE_ANALYTICS:
        return
    db.add(
        Metric(
            user_id=uid,
            action=action,
            flow=flow,
            source=source,
            duration_ms=duration,
            cohort="synthetic" if settings.EVOLVE_SYNTHETIC else "local",
        )
    )
