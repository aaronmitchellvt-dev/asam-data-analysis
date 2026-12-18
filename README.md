# ASAM Data Analysis

A practice project for vehicle data engineering. Upload ASAM MDF4 (`.mf4`) measurement files,
decode and analyze them with [asammdf](https://github.com/danielhrisca/asammdf) and pandas, and
explore the results in a TanStack + React frontend.

**Status:** exploration phase (notebooks). The app (Flask API, processing worker, frontend, AWS deploy) is next.

## Planned architecture
- **Frontend:** Vite + React + TanStack Router/Query/Table, Recharts
- **API:** Flask + SQLAlchemy on Postgres (Docker locally, Neon when deployed)
- **Processing:** a Python worker (asammdf → pandas) that runs inline locally and as an S3-triggered AWS Lambda when deployed
- **Storage:** raw MF4 in S3 → resampled Parquet in S3 → aggregates in Postgres

## Setup
Requires Python 3.12.

```bash
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
```

### Sample data (not committed)
**Simulated drives (the main data source, no DBC needed).** Generate an MF4 with decoded signals
(engine speed, vehicle speed, pedals, gear, fuel rate, coolant temp) at 100/10/1 Hz:

```bash
.venv/Scripts/python scripts/generate_sample_mf4.py                        # data/samples/sim_mixed.mf4
.venv/Scripts/python scripts/generate_sample_mf4.py --route city --mass 20000
.venv/Scripts/python scripts/generate_sample_mf4.py --no-glitches -o data/samples/clean.mf4
```

**Real CAN log (notebook 01 only).** Put these in `data/samples/`:
- A J1939 CAN log in MF4 format, e.g. a CANedge sample file (`00002081.MF4`)
- The free CSS Electronics **SAE J1939 demo DBC** (`CSS-Electronics-SAE-J1939-DEMO.dbc`)

## Backend (Flask API + processing)
Needs Docker running (for Postgres).

```bash
docker compose up -d                                        # Postgres on localhost:5433 (+ asam_test DB)
.venv/Scripts/python -m pip install -r backend/requirements.txt
cd backend
../.venv/Scripts/flask --app app db upgrade                 # create/upgrade tables
../.venv/Scripts/flask --app app run --debug                # API on http://localhost:5000
../.venv/Scripts/python -m pytest                           # tests (use the asam_test DB)
```

Settings are environment variables; copy `backend/.env.example` to `backend/.env` to change them.
By default files are stored on local disk (`backend/.storage/`) and processed in a background thread,
so no AWS account is needed for development.

### API
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/recordings` | list recordings, newest first |
| `POST` | `/api/recordings` | create a recording (`make`, `model`, `created_by`, `filename`, `file_size_bytes`, optional `description`) and get an upload URL |
| `PUT` | *upload.url* | upload the file bytes (S3 pre-signed URL, or `/api/uploads/...` locally) |
| `POST` | `/api/recordings/<id>/complete` | confirm the upload and start processing |
| `GET` | `/api/recordings/<id>` | recording, channel stats and analysis results (poll until `status` is `processed`) |
| `GET` | `/api/recordings/<id>/series?channels=A,B&max_points=2000` | downsampled time series for charts |
| `DELETE` | `/api/recordings/<id>` | delete the recording and its files |

## Frontend (Vite + React + TanStack)
Needs Node 20+ and the backend running on port 5000.

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxies /api to Flask)
npm run build        # production build + type check
```

- **TanStack Router**: file-based routes in `src/routes/` (`routeTree.gen.ts` is generated)
- **TanStack Query**: API data, cached and polled while a recording is processing (`src/api/queries.ts`)
- **TanStack Table** (v9): recordings list (sort and search) and the channel picker (row selection)
- **Recharts**: linked time-series small multiples, time-in-band and gear charts
- Uploads go straight from the browser to storage (S3 pre-signed URL) with a progress bar (`src/api/upload.ts`)

## Layout
```
scripts/inspect_mf4.py          print the structure of any MF4 file (groups, channels, CAN/J1939 summary)
scripts/generate_sample_mf4.py  simulate a truck drive (physics model) and write it as a multi-rate MF4
notebooks/01_explore_mf4.ipynb  asammdf basics, decoding J1939 by hand and with a DBC, resampling, first pandas
notebooks/02_analysis.ipynb     cleaning, merge_asof alignment, metrics, time-in-band, events, gear detection
backend/app/                    Flask app: config, models, storage (local | s3), routes
backend/processing/             mf4_reader (read/clean/align), analysis (pure pandas), pipeline (storage + DB)
backend/migrations/             Alembic migrations (Flask-Migrate)
backend/tests/                  pytest: analysis vs simulation ground truth, full API flow
docker-compose.yml              local Postgres
frontend/src/routes/            pages: / (list), /recordings/new (upload), /recordings/$recordingId (analysis)
frontend/src/api/               typed API client, query definitions, upload with progress
frontend/src/components/        tables, charts, metric tiles, shared UI
```

```bash
.venv/Scripts/python scripts/inspect_mf4.py data/samples/sim_mixed.mf4 --channels
```
