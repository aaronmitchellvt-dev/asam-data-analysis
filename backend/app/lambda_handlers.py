"""AWS Lambda entry points. Both functions run the same container image; the SAM template
picks the handler with ImageConfig.Command:

    app.lambda_handlers.api     API Gateway (HTTP API) -> Flask, via apig-wsgi
    app.lambda_handlers.worker  S3 "object created" event -> process_recording()

Module-level code runs once per cold start (the Lambda "init" phase) and is reused by
every invocation that lands on the same warm environment: create the app here, not per request.
Lambda gives init only 10 s, so the heavy processing imports (asammdf, pandas) wait until the
worker's first event instead of slowing down every API cold start.
"""

from __future__ import annotations

import logging

from apig_wsgi import make_lambda_handler

from app import create_app
from app.extensions import db

log = logging.getLogger(__name__)
app = create_app()

# Translates API Gateway events into WSGI requests for Flask, and Flask responses back.
api = make_lambda_handler(app, binary_support=True)


def worker(event: dict, context=None) -> dict:
    from app.worker import process_s3_event

    with app.app_context():
        try:
            results = process_s3_event(event)
        finally:
            db.session.remove()
    log.info("worker results: %s", results)
    return results
