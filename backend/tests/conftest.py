"""Shared fixtures. Requires the Docker Postgres (docker compose up -d), which has an asam_test DB."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

from app import create_app
from app.extensions import db
from generate_sample_mf4 import simulate_drive, to_mdf

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+psycopg://asam:asam@localhost:5433/asam_test")


@pytest.fixture(scope="session")
def truth() -> pd.DataFrame:
    """100 Hz ground truth of the default simulated drive."""
    return simulate_drive("mixed", seed=0)


def _write(truth: pd.DataFrame, path: Path, glitches: bool) -> Path:
    with to_mdf(truth, glitches=glitches, seed=0) as mdf:
        mdf.save(path)
    return path


@pytest.fixture(scope="session")
def clean_mf4(truth, tmp_path_factory) -> Path:
    return _write(truth, tmp_path_factory.mktemp("mf4") / "clean.mf4", glitches=False)


@pytest.fixture(scope="session")
def glitchy_mf4(truth, tmp_path_factory) -> Path:
    return _write(truth, tmp_path_factory.mktemp("mf4") / "glitchy.mf4", glitches=True)


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": TEST_DATABASE_URL,
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": tmp_path_factory.mktemp("storage"),
        "PROCESSING_MODE": "inline",
    })
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    yield app.test_client()
    db.session.rollback()
    db.session.execute(text("TRUNCATE recordings CASCADE"))
    db.session.commit()
