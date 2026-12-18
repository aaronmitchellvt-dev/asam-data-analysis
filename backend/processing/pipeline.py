"""process_recording(): the one function the worker runs per upload.

    raw MF4 (storage) -> read + clean -> channel stats -> align -> analyze
        -> processed Parquet (storage) + channels / analysis_results rows (Postgres)

It needs a Flask app context (for the database session and storage). Locally the API provides one.
In AWS the Lambda handler creates the app and calls this inside `with app.app_context()`.
"""

from __future__ import annotations

import io
import logging
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from asammdf import MDF
from sqlalchemy import update

from app.extensions import db
from app.models import AnalysisResult, Channel, Recording, RecordingStatus
from app.storage import get_storage, processed_key

from .analysis import _num, analyze
from .mf4_reader import UnsupportedFileError, align, channel_stats, read_groups

log = logging.getLogger(__name__)

# Statuses from which processing may start. Skipping the others makes the function safe to call
# twice for the same file: S3 event notifications are "at least once", so duplicates happen.
STARTABLE = {RecordingStatus.UPLOADED, RecordingStatus.FAILED}


def _transition(recording_id: uuid.UUID, allowed_from: set[RecordingStatus] | None,
                to: RecordingStatus) -> bool:
    """Atomically move a recording to `to`, but only if its current status is in `allowed_from`.

    A plain read-then-write ("if status == X: status = Y") has a race: two workers (or a worker
    and the API) can both read X before either writes. A single conditional UPDATE is atomic
    in the database, so exactly one caller wins; `rowcount` tells us whether it was us.
    """
    stmt = update(Recording).where(Recording.id == recording_id)
    if allowed_from is not None:
        stmt = stmt.where(Recording.status.in_(allowed_from))
    values: dict = {"status": to}
    if to == RecordingStatus.PROCESSING:
        values["error_message"] = None
    result = db.session.execute(stmt.values(**values))
    db.session.commit()
    return result.rowcount == 1


def mark_uploaded(recording_id: uuid.UUID | str) -> bool:
    """pending_upload -> uploaded. Called by both /complete and the S3-triggered worker, in
    whichever order they arrive; only the first one changes anything."""
    return _transition(uuid.UUID(str(recording_id)), {RecordingStatus.PENDING_UPLOAD},
                       RecordingStatus.UPLOADED)


def process_recording(recording_id: uuid.UUID | str, *, force: bool = False) -> RecordingStatus:
    recording_id = uuid.UUID(str(recording_id))
    if db.session.get(Recording, recording_id) is None:
        raise LookupError(f"recording {recording_id} not found")

    # Claim the work. If another worker already claimed it (or it's done), leave it alone.
    if not _transition(recording_id, None if force else STARTABLE, RecordingStatus.PROCESSING):
        status = db.session.get(Recording, recording_id, populate_existing=True).status
        log.info("skipping %s: status is %s", recording_id, status.value)
        return status
    recording = db.session.get(Recording, recording_id, populate_existing=True)

    try:
        storage = get_storage()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.mf4"
            storage.download_to(recording.storage_key, path)
            # Close the MDF before the temp dir is deleted (Windows can't delete open files).
            with MDF(path) as mdf:
                measurement_start = mdf.header.start_time
                groups = read_groups(mdf)

        stats = channel_stats(groups)
        aligned = align(groups)
        results = analyze(aligned)

        parquet = io.BytesIO()
        aligned.to_parquet(parquet)
        storage.put_bytes(processed_key(recording_id), parquet.getvalue(),
                          "application/vnd.apache.parquet")

        # Replace any outputs from an earlier run, so reprocessing is safe.
        recording.channels.clear()
        recording.analysis_results.clear()
        db.session.flush()
        for row in stats:
            numeric = {k: _num(row[k], 6) for k in ("sample_rate_hz", "min", "max", "mean", "std")}
            recording.channels.append(Channel(
                name=row["name"], unit=row["unit"], group_name=row["group_name"],
                sample_count=row["sample_count"], **numeric))
        for kind, data in results.items():
            recording.analysis_results.append(AnalysisResult(kind=kind, data=data))

        recording.measurement_start = measurement_start
        recording.duration_s = results["metrics"]["duration_s"]
        recording.channel_count = len(stats)
        recording.status = RecordingStatus.PROCESSED
        recording.processed_at = datetime.now(timezone.utc)
        db.session.commit()
        log.info("processed %s: %d channels, %d rows", recording_id, len(stats), len(aligned))

    except Exception as exc:
        db.session.rollback()
        log.exception("processing failed for %s", recording_id)
        recording = db.session.get(Recording, recording_id)
        recording.status = RecordingStatus.FAILED
        recording.error_message = (str(exc) if isinstance(exc, UnsupportedFileError)
                                   else f"{type(exc).__name__}: {exc}")
        db.session.commit()

    return recording.status
