"""Flask application factory. Run locally (from backend/):  flask --app app run --debug"""

from __future__ import annotations

import logging
import os

from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from .config import Config
from .extensions import db
from .storage import create_storage


def create_app(overrides: dict | None = None) -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(overrides or {})
    app.config["MAX_CONTENT_LENGTH"] = app.config["MAX_UPLOAD_BYTES"]

    db.init_app(app)
    if not os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        # `flask db ...` commands. Migrations run from a developer machine, never inside Lambda,
        # so skip importing Alembic there (it adds about a second to every cold start).
        from flask_migrate import Migrate

        Migrate(app, db)
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    app.extensions["storage"] = create_storage(app.config)

    from . import models  # noqa: F401  (registers the tables with SQLAlchemy/Alembic)
    from .routes import recordings, uploads

    app.register_blueprint(recordings.bp)
    if app.config["STORAGE_BACKEND"] == "local":
        app.register_blueprint(uploads.bp)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "storage": app.config["STORAGE_BACKEND"],
                "processing": app.config["PROCESSING_MODE"]}

    @app.errorhandler(HTTPException)
    def http_error(e: HTTPException):
        # JSON errors instead of Flask's default HTML pages
        return jsonify({"error": e.description}), e.code

    return app
