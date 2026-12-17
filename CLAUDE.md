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
