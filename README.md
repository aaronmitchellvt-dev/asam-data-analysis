# react-pandas-processor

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
Put these in `data/samples/`:
- A J1939 CAN log in MF4 format, e.g. a CANedge sample file (the notebooks use `00002081.MF4`)
- The free CSS Electronics **SAE J1939 demo DBC** (`CSS-Electronics-SAE-J1939-DEMO.dbc`)

## Layout
```
scripts/inspect_mf4.py        print the structure of any MF4 file (groups, channels, CAN/J1939 summary)
notebooks/01_explore_mf4.ipynb  asammdf basics, decoding J1939 by hand and with a DBC, resampling, first pandas
```

```bash
.venv/Scripts/python scripts/inspect_mf4.py data/samples/00002081.MF4 --channels
```
