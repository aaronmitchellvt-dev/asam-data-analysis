"""Recording status changes that the API and the worker both make.

Kept apart from pipeline.py on purpose: pipeline imports asammdf and pandas, which take seconds to
import. The API calls mark_uploaded() on every /complete, and in AWS it shouldn't pay that import
cost at startup (Lambda gives the init phase only 10 s).
"""

from __future__ import annotations

import uuid

from sqlalchemy import update

from app.extensions import db
from app.models import Recording, RecordingStatus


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
