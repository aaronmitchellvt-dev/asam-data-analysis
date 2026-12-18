"""The S3-event worker path, including the races that only show up once deployed."""

import uuid

from app.extensions import db
from app.models import Recording
from app.worker import process_s3_event

from tests.test_api import create, upload


def s3_event(*keys: str) -> dict:
    """Minimal shape of an S3 ObjectCreated notification."""
    return {"Records": [{"eventSource": "aws:s3", "eventName": "ObjectCreated:Put",
                         "s3": {"bucket": {"name": "test"}, "object": {"key": k}}} for k in keys]}


def uploaded_recording(client, path) -> str:
    """Create a recording and upload its file, but don't call /complete yet."""
    created = create(client, path).get_json()
    assert upload(client, created, path.read_bytes()).status_code == 200
    return created["recording"]["id"]


def test_event_before_complete(client, clean_mf4):
    """S3 can deliver the event before the browser calls /complete. It must still be processed."""
    rid = uploaded_recording(client, clean_mf4)

    assert process_s3_event(s3_event(f"raw/{rid}.mf4")) == {rid: "processed"}

    # /complete arriving afterwards is harmless and reports the current status
    response = client.post(f"/api/recordings/{rid}/complete")
    assert response.status_code == 202
    assert response.get_json()["status"] == "processed"


def test_duplicate_event_is_ignored(client, clean_mf4):
    rid = uploaded_recording(client, clean_mf4)
    process_s3_event(s3_event(f"raw/{rid}.mf4"))
    first = db.session.get(Recording, uuid.UUID(rid), populate_existing=True).processed_at

    assert process_s3_event(s3_event(f"raw/{rid}.mf4")) == {rid: "processed"}
    recording = db.session.get(Recording, uuid.UUID(rid), populate_existing=True)
    assert recording.processed_at == first            # not reprocessed
    assert len(recording.channels) == 7


def test_complete_is_idempotent(client, clean_mf4):
    rid = uploaded_recording(client, clean_mf4)
    assert client.post(f"/api/recordings/{rid}/complete").get_json()["status"] == "processed"
    assert client.post(f"/api/recordings/{rid}/complete").get_json()["status"] == "processed"


def test_irrelevant_keys_are_ignored(client):
    event = s3_event("processed/x/aligned.parquet", "raw/not-a-uuid.mf4",
                     f"raw/{uuid.uuid4()}.mf4")       # valid shape, but no such recording
    assert process_s3_event(event) == {}


def test_database_url_accepts_neon_style_urls(monkeypatch):
    from app import config

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@ep-x-pooler.us-east-1.aws.neon.tech/db"
                                       "?sslmode=require")
    assert config._database_url() == ("postgresql+psycopg://u:p@ep-x-pooler.us-east-1.aws.neon.tech"
                                      "/db?sslmode=require")
