"""Local-storage stand-in for an S3 pre-signed PUT URL. Only registered when STORAGE_BACKEND=local.

It only accepts a file for a recording that is waiting for its upload, so it can't be used
to write arbitrary files.
"""

from flask import Blueprint, abort, request
from sqlalchemy import select

from ..extensions import db
from ..models import Recording, RecordingStatus
from ..storage import get_storage

bp = Blueprint("uploads", __name__, url_prefix="/api/uploads")


@bp.put("/<path:key>")
def local_upload(key: str):
    recording = db.session.scalar(select(Recording).where(Recording.storage_key == key))
    if recording is None or recording.status != RecordingStatus.PENDING_UPLOAD:
        abort(403, "no pending upload for this key")
    get_storage().write_stream(key, request.stream)
    return "", 200
