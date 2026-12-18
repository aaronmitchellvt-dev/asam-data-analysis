"""File storage with one interface and two implementations.

Storage keys follow the raw -> processed layering used in data engineering:
    raw/<recording_id>.mf4                 the file exactly as uploaded (never modified)
    processed/<recording_id>/aligned.parquet  cleaned, aligned signals (one column per signal)

Uploads never pass through our API in S3 mode: `presign_upload` returns a short-lived URL that
lets the browser PUT the file straight into the bucket. LocalStorage imitates that by returning a
URL to this API's own /api/uploads endpoint, so the frontend code is the same in both modes.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import BinaryIO, Protocol

from flask import current_app, url_for


def raw_key(recording_id) -> str:
    return f"raw/{recording_id}.mf4"


def processed_key(recording_id, name: str = "aligned.parquet") -> str:
    return f"processed/{recording_id}/{name}"


class Storage(Protocol):
    def presign_upload(self, key: str, content_type: str) -> dict: ...
    def exists(self, key: str) -> bool: ...
    def download_to(self, key: str, path: Path) -> None: ...
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def delete(self, keys: list[str]) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):          # block "../../" path traversal
            raise ValueError(f"invalid storage key: {key}")
        return path

    def presign_upload(self, key: str, content_type: str) -> dict:
        url = url_for("uploads.local_upload", key=key, _external=True)  # needs a request context
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def write_stream(self, key: str, stream: BinaryIO) -> int:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            shutil.copyfileobj(stream, f, length=1024 * 1024)
        return path.stat().st_size

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def download_to(self, key: str, path: Path) -> None:
        shutil.copyfile(self._path(key), path)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, keys: list[str]) -> None:
        for key in keys:
            self._path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, bucket: str, region: str):
        import boto3  # imported here so local mode doesn't need AWS libraries configured

        if not bucket:
            raise ValueError("S3_BUCKET must be set when STORAGE_BACKEND=s3")
        self.bucket = bucket
        self.s3 = boto3.client("s3", region_name=region)

    def presign_upload(self, key: str, content_type: str) -> dict:
        url = self.s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=15 * 60,
        )
        # The browser must send the same Content-Type it was signed with, or S3 rejects the PUT.
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def download_to(self, key: str, path: Path) -> None:
        self.s3.download_file(self.bucket, key, str(path))

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get_bytes(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, keys: list[str]) -> None:
        if keys:
            self.s3.delete_objects(Bucket=self.bucket,
                                   Delete={"Objects": [{"Key": k} for k in keys]})


def create_storage(config) -> Storage:
    if config["STORAGE_BACKEND"] == "s3":
        return S3Storage(config["S3_BUCKET"], config["AWS_REGION"])
    return LocalStorage(config["LOCAL_STORAGE_DIR"])


def get_storage() -> Storage:
    return current_app.extensions["storage"]
