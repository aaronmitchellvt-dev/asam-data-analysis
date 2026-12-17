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

## Data facts (sample file)
- `00002081.MF4` holds raw J1939 CAN frames (all 29-bit IDs), about 196 s long, 145k frames.
- The demo DBC decodes only EngineSpeed (EEC1, PGN 0xF004) and WheelBasedVehicleSpeed (CCVS1, PGN 0xFEF1).
- Several ECUs broadcast the same PGN, and `extract_bus_logging` keeps only one source address per
  message, so reconcile decoded counts against raw counts.
