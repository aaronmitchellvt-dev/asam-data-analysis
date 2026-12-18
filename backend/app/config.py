"""Settings come from environment variables (or backend/.env locally, see .env.example)."""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Must run before the Config class body below, which reads the environment at import time.
# Real environment variables win over .env values.
load_dotenv(BACKEND_DIR / ".env")


def _database_url() -> str:
    """DATABASE_URL directly (local dev), or read from SSM Parameter Store (deployed).

    In AWS the connection string is a SecureString parameter, so it never appears in the
    template, the Lambda console or the repo. It's read once per cold start.
    """
    url = os.getenv("DATABASE_URL")
    parameter = os.getenv("DATABASE_URL_SSM_PARAMETER")
    if not url and parameter:
        import boto3

        ssm = boto3.client("ssm")
        url = ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]
    url = url or "postgresql+psycopg://asam:asam@localhost:5433/asam"
    # Hosted Postgres (e.g. Neon) hands out "postgresql://..." URLs; tell SQLAlchemy to use psycopg 3.
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


class Config:
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {
        # Serverless Postgres (and Lambda environments frozen between requests) can leave pooled
        # connections dead; ping before use and recycle old ones instead of failing a request.
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": int(os.getenv("DB_POOL_SIZE", 5)),
    }

    # "local": files on disk, served by this API (no AWS needed)
    # "s3":    files in an S3 bucket, uploaded by the browser with pre-signed URLs
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")
    LOCAL_STORAGE_DIR = Path(os.getenv("LOCAL_STORAGE_DIR", BACKEND_DIR / ".storage"))
    S3_BUCKET = os.getenv("S3_BUCKET", "")
    AWS_REGION = os.getenv("AWS_REGION", "us-east-1")

    # "inline": process inside the /complete request (simple, used by tests)
    # "thread": process in a background thread (local dev, so the UI can show "processing")
    # "lambda": do nothing here, because an S3 upload event triggers the worker Lambda
    PROCESSING_MODE = os.getenv("PROCESSING_MODE", "thread")

    MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 500 * 1024 * 1024))
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
