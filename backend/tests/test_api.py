"""API tests: the full upload -> process -> query flow against the test Postgres DB."""

import uuid
from urllib.parse import urlparse

import pytest

from app.extensions import db
from app.models import Recording, RecordingStatus
from processing.pipeline import process_recording

META = {"make": "Northwind", "model": "NX-12", "created_by": "tester",
        "description": "simulated mixed route"}


def create(client, path, **overrides):
    body = {**META, "filename": path.name, "file_size_bytes": path.stat().st_size, **overrides}
    return client.post("/api/recordings", json=body)


def upload(client, created, data: bytes):
    target = created["upload"]
    return client.put(urlparse(target["url"]).path, data=data, headers=target["headers"])


def upload_and_process(client, path, data=None):
    created = create(client, path).get_json()
    assert upload(client, created, data if data is not None else path.read_bytes()).status_code == 200
    rid = created["recording"]["id"]
    assert client.post(f"/api/recordings/{rid}/complete").status_code == 202
    return rid


def test_full_upload_flow(client, glitchy_mf4):
    response = create(client, glitchy_mf4)
    assert response.status_code == 201
    created = response.get_json()
    assert created["recording"]["status"] == "pending_upload"
    assert created["upload"]["method"] == "PUT"

    assert upload(client, created, glitchy_mf4.read_bytes()).status_code == 200
    rid = created["recording"]["id"]
    assert client.post(f"/api/recordings/{rid}/complete").status_code == 202

    detail = client.get(f"/api/recordings/{rid}").get_json()
    assert detail["status"] == "processed", detail["error_message"]
    assert detail["channel_count"] == 7
    assert {c["name"] for c in detail["channels"]} >= {"EngineSpeed", "EngineFuelRate"}
    assert set(detail["analysis"]) == {"metrics", "speed_bands", "harsh_braking",
                                       "rpm_bands", "gear_usage"}
    assert detail["analysis"]["metrics"]["distance_km"] == pytest.approx(15.17, abs=0.05)
    assert detail["measurement_start"].startswith("2026-03-14")

    series = client.get(f"/api/recordings/{rid}/series"
                        "?channels=WheelBasedVehicleSpeed,EngineSpeed&max_points=300").get_json()
    assert series["channels"] == ["WheelBasedVehicleSpeed", "EngineSpeed"]
    assert len(series["t"]) <= 300
    assert "EngineFuelRate" in series["available"]

    listing = client.get("/api/recordings").get_json()
    assert [r["id"] for r in listing] == [rid]

    assert client.delete(f"/api/recordings/{rid}").status_code == 204
    assert client.get(f"/api/recordings/{rid}").status_code == 404


@pytest.mark.parametrize("overrides, message", [
    ({"make": ""}, "'make' is required"),
    ({"created_by": None}, "'created_by' is required"),
    ({"filename": "notes.csv"}, "only .mf4 files"),
    ({"file_size_bytes": 0}, "positive integer"),
])
def test_create_validation(client, clean_mf4, overrides, message):
    response = create(client, clean_mf4, **overrides)
    assert response.status_code == 400
    assert message in response.get_json()["error"]


def test_complete_requires_upload(client, clean_mf4):
    rid = create(client, clean_mf4).get_json()["recording"]["id"]
    response = client.post(f"/api/recordings/{rid}/complete")
    assert response.status_code == 400


def test_upload_rejected_for_unknown_key(client):
    response = client.put("/api/uploads/raw/not-a-recording.mf4", data=b"x")
    assert response.status_code == 403


def test_corrupt_file_is_marked_failed(client, clean_mf4):
    rid = upload_and_process(client, clean_mf4, data=b"this is not an mf4 file")
    detail = client.get(f"/api/recordings/{rid}").get_json()
    assert detail["status"] == "failed"
    assert detail["error_message"]


def test_series_before_processing_is_409(client, clean_mf4):
    rid = create(client, clean_mf4).get_json()["recording"]["id"]
    assert client.get(f"/api/recordings/{rid}/series").status_code == 409


def test_processing_is_idempotent(client, clean_mf4):
    rid = upload_and_process(client, clean_mf4)
    # A duplicate trigger (e.g. S3 delivering the same event twice) must not reprocess.
    assert process_recording(rid) == RecordingStatus.PROCESSED
    # force=True reprocesses and replaces outputs rather than duplicating them.
    assert process_recording(rid, force=True) == RecordingStatus.PROCESSED
    recording = db.session.get(Recording, uuid.UUID(rid))
    assert len(recording.channels) == 7
    assert len({r.kind for r in recording.analysis_results}) == len(recording.analysis_results)
