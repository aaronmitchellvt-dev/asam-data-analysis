"""Turn an S3 "object created" event into processing work. Needs an app context.

Kept separate from lambda_handlers.py (which builds the production app at import time)
so tests can call it with the test app.
"""

from __future__ import annotations

import logging
import re
import uuid
from urllib.parse import unquote_plus

from processing.pipeline import mark_uploaded, process_recording

from .extensions import db
from .models import Recording

log = logging.getLogger(__name__)
RAW_KEY = re.compile(r"raw/(?P<id>[0-9a-f-]{36})\.mf4")


def process_s3_event(event: dict) -> dict[str, str]:
    """Process every uploaded MF4 in the event (usually exactly one). Returns {id: status}.

    process_recording() records failures on the recording itself, so a bad file doesn't raise
    here. Only infrastructure errors (e.g. the database is unreachable) raise, and then Lambda's
    built-in async retry tries again.
    """
    results: dict[str, str] = {}
    for record in event.get("Records", []):
        key = unquote_plus(record["s3"]["object"]["key"])  # keys arrive URL-encoded
        match = RAW_KEY.fullmatch(key)
        if not match:
            log.warning("ignoring unexpected key %s", key)
            continue
        recording_id = uuid.UUID(match["id"])
        if db.session.get(Recording, recording_id) is None:
            log.warning("no recording row for %s; ignoring", key)
            continue
        mark_uploaded(recording_id)  # no-op if /complete already did it
        results[str(recording_id)] = process_recording(recording_id).value
    return results
