# ASAM Data Analysis

A practice project for vehicle data engineering. Upload ASAM MDF4 (`.mf4`) measurement files,
decode and analyze them with [asammdf](https://github.com/danielhrisca/asammdf) and pandas, and
explore the results in a TanStack + React frontend.

**Status:** working app (notebooks, Flask API, processing worker, frontend) with an AWS deploy (SAM).
Next: AI-written drive summaries (Bedrock), then Cognito login.

## Architecture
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
.venv/Scripts/python -m pip install -r backend/requirements-dev.txt   # runtime deps + pytest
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

## Deploy to AWS
```
Browser -> CloudFront -> /*     -> S3 bucket (React build)
                      -> /api/* -> API Gateway (HTTP API) -> ApiFunction (Flask on Lambda) -> Neon Postgres
Browser -> pre-signed PUT -> data bucket raw/<id>.mf4 -> S3 event -> WorkerFunction (asammdf + pandas)
                                                         -> processed/<id>/aligned.parquet + Postgres rows
```
Both Lambda functions run the same container image (`backend/Dockerfile`), with different handlers in
`backend/app/lambda_handlers.py`. Everything is defined in `infra/template.yaml` (AWS SAM).

**Needs:** AWS CLI (configured), [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html),
Docker running, Node 20+, and a [Neon](https://neon.tech) project (AWS us-east-1).

> **Git Bash on Windows** rewrites arguments and environment variables that start with `/` into
> Windows paths (`/asam-data-analysis/...` becomes `C:/Program Files/Git/asam-data-analysis/...`).
> `MSYS_NO_PATHCONV=1` turns that off for the commands below that pass SSM parameter names.

**1. Store the database URL in SSM** (once). Run this in Git Bash. It's a single command, so paste
all of it; it then prompts for the connection string. Paste Neon's string at the prompt (nothing is
shown) and press Enter. `read -s` keeps the secret out of your shell history and off the screen:
```bash
read -rsp "Neon connection string: " NEON_URL && echo && \
  MSYS_NO_PATHCONV=1 aws ssm put-parameter --name /asam-data-analysis/database-url --type SecureString \
    --value "$NEON_URL" --region us-east-1 --overwrite; \
  unset NEON_URL
```

**2. Create the tables in Neon** (again after every new migration). The URL is read from SSM:
```bash
cd backend
MSYS_NO_PATHCONV=1 DATABASE_URL= DATABASE_URL_SSM_PARAMETER=/asam-data-analysis/database-url \
  ../.venv/Scripts/flask --app app db upgrade
```

**3. Build and deploy the backend** (builds the Docker image, pushes it to ECR, creates or updates the stack):
```bash
cd infra
sam build
sam deploy          # settings come from infra/samconfig.toml; review the change set, then confirm
```

**4. Deploy the frontend** (builds it, uploads to the frontend bucket, refreshes CloudFront):
```bash
bash scripts/deploy_frontend.sh   # prints the site URL
```

**ECR cleanup** (once, after the first deploy): every deploy pushes a new image, about 340 MB
compressed per function, billed monthly. Keep only the 3 newest in each of SAM's repositories:
```bash
POLICY='{"rules":[{"rulePriority":1,"description":"Keep the 3 newest images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":3},"action":{"type":"expire"}}]}'
for repo in $(aws ecr describe-repositories --query "repositories[?starts_with(repositoryName,'asamdataanalysis')].repositoryName" --output text); do
  MSYS_NO_PATHCONV=1 aws ecr put-lifecycle-policy --repository-name "$repo" --lifecycle-policy-text "$POLICY"
done
```

**Logs:** `sam logs --stack-name asam-data-analysis -n WorkerFunction --tail` (or `ApiFunction`).
**Tear down:** `sam delete` from `infra/` (empty the two buckets first; the Neon project is separate).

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
backend/Dockerfile              Lambda container image (both functions)
docker-compose.yml              local Postgres
infra/template.yaml             AWS SAM: buckets, Lambda functions, HTTP API, CloudFront
scripts/deploy_frontend.sh      build the frontend and publish it to S3 + CloudFront
frontend/src/routes/            pages: / (list), /recordings/new (upload), /recordings/$recordingId (analysis)
frontend/src/api/               typed API client, query definitions, upload with progress
frontend/src/components/        tables, charts, metric tiles, shared UI
```

```bash
.venv/Scripts/python scripts/inspect_mf4.py data/samples/sim_mixed.mf4 --channels
```
