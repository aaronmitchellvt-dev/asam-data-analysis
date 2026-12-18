"""Database tables (SQLAlchemy 2.0 typed style).

recordings        one uploaded MF4 file plus its user-entered metadata and processing status
channels          one row per signal found in the file, with summary stats
analysis_results  JSON blobs from the analysis (metrics, bands, events, ...), one per kind
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, BigInteger, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RecordingStatus(str, enum.Enum):
    PENDING_UPLOAD = "pending_upload"   # row created, waiting for the browser to upload the file
    UPLOADED = "uploaded"               # file is in storage, waiting for processing
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class Recording(db.Model):
    __tablename__ = "recordings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    make: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    original_filename: Mapped[str] = mapped_column(String(255))
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)

    status: Mapped[RecordingStatus] = mapped_column(
        Enum(RecordingStatus, name="recording_status",
             values_callable=lambda e: [m.value for m in e]),
        default=RecordingStatus.PENDING_UPLOAD)
    error_message: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Filled in by processing, from the file itself
    measurement_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_s: Mapped[float | None] = mapped_column(Float)
    channel_count: Mapped[int | None] = mapped_column(Integer)

    channels: Mapped[list[Channel]] = relationship(
        back_populates="recording", cascade="all, delete-orphan", order_by="Channel.id")
    analysis_results: Mapped[list[AnalysisResult]] = relationship(
        back_populates="recording", cascade="all, delete-orphan")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "make": self.make,
            "model": self.model,
            "description": self.description,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat(),
            "original_filename": self.original_filename,
            "file_size_bytes": self.file_size_bytes,
            "status": self.status.value,
            "error_message": self.error_message,
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
            "measurement_start": (self.measurement_start.isoformat()
                                  if self.measurement_start else None),
            "duration_s": self.duration_s,
            "channel_count": self.channel_count,
        }


class Channel(db.Model):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    unit: Mapped[str | None] = mapped_column(String(50))
    group_name: Mapped[str | None] = mapped_column(String(255))
    sample_count: Mapped[int] = mapped_column(Integer)
    sample_rate_hz: Mapped[float | None] = mapped_column(Float)
    min: Mapped[float | None] = mapped_column(Float)
    max: Mapped[float | None] = mapped_column(Float)
    mean: Mapped[float | None] = mapped_column(Float)
    std: Mapped[float | None] = mapped_column(Float)

    recording: Mapped[Recording] = relationship(back_populates="channels")

    def to_dict(self) -> dict[str, Any]:
        return {c: getattr(self, c) for c in (
            "name", "unit", "group_name", "sample_count", "sample_rate_hz",
            "min", "max", "mean", "std")}


class AnalysisResult(db.Model):
    __tablename__ = "analysis_results"
    __table_args__ = (UniqueConstraint("recording_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(50))   # "metrics", "speed_bands", "harsh_braking", ...
    # JSONB on Postgres (queryable, indexable); plain JSON elsewhere
    data: Mapped[Any] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    recording: Mapped[Recording] = relationship(back_populates="analysis_results")
