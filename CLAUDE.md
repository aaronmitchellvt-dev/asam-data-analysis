# Project notes for Claude

## Purpose
This is a learning project: the owner is new to pandas and asammdf. Explain the data concepts
(MDF structure, J1939, resampling, pandas operations) in comments and notebooks, and don't just produce code.
The plan is notebook first: prototype analysis in `notebooks/`, then move tested functions into the app.

## Rules
- **Never mention the owner's employer by name anywhere in the repo**: code, comments, docs,
  commits or sample data. Use neutral terms ("vehicle", "truck") and invented makes and models.
- Sample data (`data/`) is gitignored. Never commit MF4 or DBC files.
- Charts: no dual-axis plots. Signals with different units go in stacked subplots.

## Environment
- Windows, Python 3.12 venv at `.venv/` (`.venv/Scripts/python`)
- Run notebooks with the `.venv` kernel. Notebook paths are relative to `notebooks/` (`../data/samples`).

## Backend conventions
- Run from `backend/`: `../.venv/Scripts/flask --app app ...` and `../.venv/Scripts/python -m pytest`.
  Tests need `docker compose up -d` (Postgres on host port **5433**, test DB `asam_test`).
- `processing/mf4_reader.py` and `processing/analysis.py` are pure (no Flask/DB). Only
  `processing/pipeline.py` touches storage and the DB. Keep it that way so the Lambda worker can reuse them.
- Storage keys: `raw/<id>.mf4` and `processed/<id>/aligned.parquet`. `STORAGE_BACKEND` is local|s3.
  `PROCESSING_MODE` is inline (tests) | thread (local dev) | lambda (deployed).
- `process_recording()` must stay idempotent (S3 events can be delivered twice).
- Schema changes: edit models, then `flask db migrate -m ...`, review the file, then `flask db upgrade`.
  Apply them to Neon too (README, "Deploy to AWS", step 2).
- `requirements.txt` is what ships in the Lambda image; test-only packages go in `requirements-dev.txt`.

## Deploy (AWS SAM, `infra/`)
- One container image (`backend/Dockerfile`), two functions: `app.lambda_handlers.api` (Flask via apig-wsgi,
  behind an HTTP API) and `app.lambda_handlers.worker` (S3 `raw/*.mf4` ObjectCreated event).
- Deployed status flow: `/complete` and the S3 event can arrive in either order. Both go through the atomic
  `mark_uploaded()`/`_transition()` in `pipeline.py`; keep those conditional UPDATEs.
- **Keep the API's startup light.** Lambda allows 10 s for init. Never import asammdf, pandas, pyarrow
  or `processing.pipeline` at module level in `app/` (import them inside the route or function that
  needs them); `processing/status.py` exists so the API can update statuses without asammdf.
  Normal cold starts are about 1.5 s; the first one after a deploy is about 10 s (image caching).
- Git Bash rewrites `/…` arguments and env vars into Windows paths: prefix AWS commands that pass
  SSM names or `/…` values with `MSYS_NO_PATHCONV=1`.
- The DB URL lives in SSM (`/asam-data-analysis/database-url`, SecureString). Never put it in the repo or chat.
- CloudFront serves the frontend and forwards `/api/*` to API Gateway, so the app is same-origin in production.
- Validate the template with `.venv/Scripts/cfn-lint infra/template.yaml` (or `sam validate --lint`).

## Frontend conventions
- Node 26 is installed at `C:\Program Files\nodejs`, but `~/.bashrc` loads nvm (default v16), so in Git Bash
  prefix commands with `export PATH="/c/Program Files/nodejs:$PATH"`.
- Versions are newer than most examples online: **TanStack Table v9** (`useTable`, explicit
  `tableFeatures({...})`, `table.FlexRender`; docs ship in `node_modules/@tanstack/*/skills/`),
  **TypeScript 7**, **Vite 8**, **Recharts 3**. Check installed APIs before writing code.
- Query keys: `['recordings']` > `['recordings', id]` > `['recordings', id, 'series', ...]`; define
  queries with `queryOptions` in `src/api/queries.ts`, prefetch in route loaders with `ensureQueryData`.
- Colors are CSS variables in `src/index.css` (light/dark). Charts: one signal per chart (small
  multiples with `syncId`), no dual axes, status shown as icon + label.
- `npm run build` = vite build (also regenerates `routeTree.gen.ts`) + `tsc --noEmit`.

## Data facts
- **Use simulated drives by default** (`scripts/generate_sample_mf4.py`). They have decoded signals
  (no DBC needed) in groups Engine (100 Hz), Vehicle (10 Hz) and FuelAndThermal (1 Hz), with optional glitches
  (J1939 not-available values, an 8 s dropout). `simulate_drive()` returns the 100 Hz ground truth
  for tests; it's deterministic per seed.
- Use `get_group(i, time_from_zero=False)`, because the default shifts each group to its own t=0 and misaligns them.
- Analysis approach (notebook 02): clean per group → `pd.merge_asof` onto a 0.1 s grid → metrics.
- `00002081.MF4` (real, notebook 01 only) holds raw J1939 CAN frames (all 29-bit IDs), about 196 s long, 145k frames.
- The demo DBC decodes only EngineSpeed (EEC1, PGN 0xF004) and WheelBasedVehicleSpeed (CCVS1, PGN 0xFEF1).
- Several ECUs broadcast the same PGN, and `extract_bus_logging` keeps only one source address per
  message, so reconcile decoded counts against raw counts.
