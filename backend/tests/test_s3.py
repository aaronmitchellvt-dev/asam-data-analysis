"""Opt-in tests against the real S3 bucket in S3_BUCKET (from backend/.env).

Run with:  ../.venv/Scripts/python -m pytest -m s3
They use your AWS CLI credentials, write a few objects and delete them again.
"""

import os
import urllib.request
import uuid

import pytest

from app import create_app
from app.config import Config
from app.storage import S3Storage, processed_key

from tests.conftest import TEST_DATABASE_URL

pytestmark = [
    pytest.mark.s3,
    pytest.mark.skipif(not Config.S3_BUCKET, reason="S3_BUCKET is not set"),
]
BROWSER_ORIGIN = "http://localhost:5173"


def http(method: str, url: str, data: bytes | None = None, headers: dict | None = None):
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    with urllib.request.urlopen(request) as response:
        return response.status, dict(response.headers)


@pytest.fixture(scope="module")
def storage():
    return S3Storage(Config.S3_BUCKET, Config.AWS_REGION)


def test_presigned_put_roundtrip(storage):
    key = f"smoke-tests/{uuid.uuid4()}.bin"
    payload = os.urandom(1024)
    upload = storage.presign_upload(key, "application/octet-stream")
    try:
        # What the browser does: PUT straight to S3 with the signed Content-Type
        status, _ = http("PUT", upload["url"], payload, upload["headers"])
        assert status == 200
        assert storage.exists(key)
        assert storage.get_bytes(key) == payload
    finally:
        storage.delete([key])
    # A missing key must read as "doesn't exist" (needs s3:ListBucket, else S3 answers 403)
    assert not storage.exists(key)


def test_cors_allows_browser_upload(storage):
    """The browser sends an OPTIONS preflight before a cross-origin PUT; S3 must approve it."""
    upload = storage.presign_upload(f"smoke-tests/{uuid.uuid4()}.bin", "application/octet-stream")
    status, headers = http("OPTIONS", upload["url"], headers={
        "Origin": BROWSER_ORIGIN,
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "content-type",
    })
    assert status == 200
    assert headers.get("Access-Control-Allow-Origin") == BROWSER_ORIGIN


def test_full_flow_on_s3(app, glitchy_mf4, storage):
    """Same flow as test_api.test_full_upload_flow, but the file really goes through S3."""
    s3_app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": TEST_DATABASE_URL,
        "STORAGE_BACKEND": "s3",
        "PROCESSING_MODE": "inline",
    })
    client = s3_app.test_client()
    with s3_app.app_context():
        created = client.post("/api/recordings", json={
            "make": "Northwind", "model": "NX-12", "created_by": "s3-smoke-test",
            "filename": glitchy_mf4.name, "file_size_bytes": glitchy_mf4.stat().st_size,
        }).get_json()
        rid = created["recording"]["id"]
        upload = created["upload"]
        assert upload["url"].startswith("https://")

        try:
            status, _ = http("PUT", upload["url"], glitchy_mf4.read_bytes(), upload["headers"])
            assert status == 200
            assert client.post(f"/api/recordings/{rid}/complete").status_code == 202

            detail = client.get(f"/api/recordings/{rid}").get_json()
            assert detail["status"] == "processed", detail["error_message"]
            assert storage.exists(processed_key(rid))
            series = client.get(f"/api/recordings/{rid}/series?max_points=100").get_json()
            assert len(series["t"]) <= 100
        finally:
            assert client.delete(f"/api/recordings/{rid}").status_code in (204, 404)

        assert not storage.exists(f"raw/{rid}.mf4")
        assert not storage.exists(processed_key(rid))
