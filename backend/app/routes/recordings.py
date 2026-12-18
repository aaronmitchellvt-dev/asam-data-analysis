"""Recordings API.

Upload flow (same for local and S3 storage):
    1. POST /api/recordings             metadata in -> row (pending_upload) + upload URL out
    2. PUT  <upload.url>                the browser sends the file bytes to storage directly
    3. POST /api/recordings/<id>/complete   confirms the upload and starts processing
    4. GET  /api/recordings/<id>        poll until status is "processed" (or "failed")
"""

from __future__ import annotations

import io
import uuid
from concurrent.futures import ThreadPoolExecutor

from flask import Blueprint, abort, current_app, jsonify, request
from sqlalchemy import select

# Only the light status module is imported up front. pandas, asammdf and the pipeline are imported
# inside the routes that need them, so the API starts fast (in AWS Lambda, startup is time-limited).
from processing.status import mark_uploaded

from ..extensions import db
from ..models import Recording, RecordingStatus
from ..storage import get_storage, processed_key, raw_key

bp = Blueprint("recordings", __name__, url_prefix="/api/recordings")

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="processing")
MF4_CONTENT_TYPE = "application/octet-stream"


def _get_or_404(recording_id: str) -> Recording:
    try:
        rid = uuid.UUID(recording_id)
    except ValueError:
        abort(404, "recording not found")
    recording = db.session.get(Recording, rid)
    if recording is None:
        abort(404, "recording not found")
    return recording


def _required_str(body: dict, field: str, max_len: int) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        abort(400, f"'{field}' is required")
    if len(value.strip()) > max_len:
        abort(400, f"'{field}' must be at most {max_len} characters")
    return value.strip()


@bp.get("")
def list_recordings():
    rows = db.session.scalars(select(Recording).order_by(Recording.created_at.desc())).all()
    return jsonify([r.to_dict() for r in rows])


@bp.post("")
def create_recording():
    body = request.get_json(silent=True) or {}
    make = _required_str(body, "make", 100)
    model = _required_str(body, "model", 100)
    created_by = _required_str(body, "created_by", 100)
    filename = _required_str(body, "filename", 255)
    description = (body.get("description") or "").strip() or None

    if not filename.lower().endswith(".mf4"):
        abort(400, "only .mf4 files are supported")
    size = body.get("file_size_bytes")
    if not isinstance(size, int) or size <= 0:
        abort(400, "'file_size_bytes' must be a positive integer")
    if size > current_app.config["MAX_UPLOAD_BYTES"]:
        abort(400, f"file is larger than {current_app.config['MAX_UPLOAD_BYTES']} bytes")

    recording_id = uuid.uuid4()
    recording = Recording(
        id=recording_id, make=make, model=model, description=description,
        created_by=created_by, original_filename=filename, file_size_bytes=size,
        storage_key=raw_key(recording_id),
    )
    db.session.add(recording)
    db.session.commit()

    upload = get_storage().presign_upload(recording.storage_key, MF4_CONTENT_TYPE)
    return jsonify({"recording": recording.to_dict(), "upload": upload}), 201


@bp.post("/<recording_id>/complete")
def complete_upload(recording_id: str):
    """Idempotent: safe to call again, and safe if the S3-triggered worker got there first
    (S3 can fire the upload event before the browser's /complete request arrives)."""
    recording = _get_or_404(recording_id)
    if recording.status == RecordingStatus.PENDING_UPLOAD:
        if not get_storage().exists(recording.storage_key):
            abort(400, "file has not been uploaded yet")
        mark_uploaded(recording.id)
        db.session.refresh(recording)
    if recording.status != RecordingStatus.UPLOADED:
        # Already processing/processed/failed: nothing to start, just report where it is.
        return jsonify(recording.to_dict()), 202

    mode = current_app.config["PROCESSING_MODE"]
    if mode in ("inline", "thread"):
        from processing.pipeline import process_recording
    if mode == "inline":
        process_recording(recording.id)
        db.session.refresh(recording)
    elif mode == "thread":
        app = current_app._get_current_object()

        def run(rid=recording.id):
            with app.app_context():
                process_recording(rid)

        _executor.submit(run)
    # mode == "lambda": the S3 upload event triggers the worker, so there's nothing to do here.

    return jsonify(recording.to_dict()), 202


@bp.get("/<recording_id>")
def get_recording(recording_id: str):
    recording = _get_or_404(recording_id)
    return jsonify({
        **recording.to_dict(),
        "channels": [c.to_dict() for c in recording.channels],
        "analysis": {r.kind: r.data for r in recording.analysis_results},
    })


@bp.get("/<recording_id>/series")
def get_series(recording_id: str):
    """Chart data: ?channels=A,B&max_points=2000 -> {t: [...], series: {A: [...], B: [...]}}"""
    recording = _get_or_404(recording_id)
    if recording.status != RecordingStatus.PROCESSED:
        abort(409, "recording has not been processed yet")

    import pandas as pd

    from processing.analysis import downsample

    df = pd.read_parquet(io.BytesIO(get_storage().get_bytes(processed_key(recording.id))))
    requested = [c for c in request.args.get("channels", "").split(",") if c]
    unknown = sorted(set(requested) - set(df.columns))
    if unknown:
        abort(400, f"unknown channels: {', '.join(unknown)}")
    columns = requested or list(df.columns[:2])
    max_points = min(request.args.get("max_points", 2000, type=int), 20_000)

    return jsonify({"channels": columns, "available": list(df.columns),
                    **downsample(df, columns, max_points)})


@bp.delete("/<recording_id>")
def delete_recording(recording_id: str):
    recording = _get_or_404(recording_id)
    get_storage().delete([recording.storage_key, processed_key(recording.id)])
    db.session.delete(recording)
    db.session.commit()
    return "", 204
