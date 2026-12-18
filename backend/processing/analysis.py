"""Analysis on an aligned DataFrame (regular time grid, one column per signal).

Every function returns plain Python data (dicts/lists of numbers) ready to store as JSON.
Functions check which signals exist, because uploaded files won't all have the same channels.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

SPEED = "WheelBasedVehicleSpeed"   # km/h
RPM = "EngineSpeed"                # rpm
FUEL = "EngineFuelRate"            # L/h
GEAR = "TransCurrentGear"

SPEED_BANDS = ([-np.inf, 1, 20, 50, 70, 80, np.inf],
               ["stopped", "1-20", "20-50", "50-70", "70-80", "80+"])
RPM_BANDS = ([-np.inf, 700, 1100, 1400, 1700, np.inf],
             ["idle (<700)", "700-1100", "1100-1400", "1400-1700", "1700+"])


def raster_of(df: pd.DataFrame) -> float:
    return float(np.median(np.diff(df.index.to_numpy()))) if len(df) > 1 else 0.0


def _num(value, digits: int = 3):
    """numpy/pandas number -> plain float for JSON; NaN/inf -> None."""
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) or math.isinf(value) else round(value, digits)


def compute_metrics(df: pd.DataFrame) -> dict:
    dt = raster_of(df)
    result: dict = {"duration_s": _num(len(df) * dt, 1)}

    if SPEED in df:
        speed = df[SPEED]
        moving = speed > 1
        distance_km = (speed / 3.6 * dt).sum() / 1000
        result.update({
            "distance_km": _num(distance_km),
            "max_speed_kmh": _num(speed.max(), 1),
            "avg_moving_speed_kmh": _num(speed[moving].mean(), 1),
            "moving_pct": _num(moving.mean() * 100, 1),
        })
        if RPM in df:
            result["idle_pct"] = _num((~moving & (df[RPM] > 400)).mean() * 100, 1)
        if FUEL in df:
            fuel_l = (df[FUEL] * dt / 3600).sum()
            result["fuel_used_l"] = _num(fuel_l)
            result["fuel_l_per_100km"] = (_num(fuel_l / distance_km * 100, 1)
                                          if distance_km > 0.1 else None)
    if RPM in df:
        result["max_rpm"] = _num(df[RPM].max(), 0)
    return result


def time_in_bands(series: pd.Series, bins: list[float], labels: list[str]) -> list[dict]:
    dt = raster_of(series.to_frame())
    counts = pd.cut(series, bins=bins, labels=labels).value_counts(sort=False)
    total = counts.sum()
    return [{"band": str(band), "seconds": _num(n * dt, 1),
             "pct": _num(n / total * 100 if total else 0, 1)}
            for band, n in counts.items()]


def detect_harsh_braking(speed_kmh: pd.Series, threshold_mps2: float = -2.5) -> list[dict]:
    """Runs of rows where smoothed deceleration is below the threshold.

    `(mask != mask.shift()).cumsum()` gives each run of consecutive equal values its own id.
    """
    dt = raster_of(speed_kmh.to_frame())
    window = max(round(1 / dt), 1)                         # 1 s centered rolling mean
    accel = (speed_kmh / 3.6).rolling(window, center=True).mean().diff() / dt
    harsh = accel < threshold_mps2
    run_id = (harsh != harsh.shift()).cumsum()
    events = []
    for _, run in accel[harsh].groupby(run_id[harsh]):
        first, last = run.index[0], run.index[-1]
        events.append({
            "start_s": _num(first, 1),
            "end_s": _num(last, 1),
            "speed_start_kmh": _num(speed_kmh[first], 1),
            "speed_end_kmh": _num(speed_kmh[last], 1),
            "min_accel_mps2": _num(run.min(), 2),
        })
    return events


def gear_usage(df: pd.DataFrame) -> list[dict]:
    dt = raster_of(df)
    gear = df[GEAR].round()
    agg = {"seconds": (GEAR, "size")}
    if FUEL in df:
        agg["avg_fuel_lph"] = (FUEL, "mean")
    table = df.assign(**{GEAR: gear}).groupby(GEAR).agg(**agg)
    return [{"gear": int(g), "seconds": _num(row["seconds"] * dt, 1),
             **({"avg_fuel_lph": _num(row["avg_fuel_lph"], 1)} if FUEL in df else {})}
            for g, row in table.iterrows()]


def analyze(df: pd.DataFrame) -> dict[str, object]:
    """Run every analysis that the available signals allow. Keys become analysis_results.kind."""
    results: dict[str, object] = {"metrics": compute_metrics(df)}
    if SPEED in df:
        results["speed_bands"] = time_in_bands(df[SPEED], *SPEED_BANDS)
        results["harsh_braking"] = detect_harsh_braking(df[SPEED])
    if RPM in df:
        results["rpm_bands"] = time_in_bands(df[RPM], *RPM_BANDS)
    if GEAR in df:
        results["gear_usage"] = gear_usage(df)
    return results


def downsample(df: pd.DataFrame, columns: list[str], max_points: int = 2000) -> dict:
    """Thin a DataFrame for charting: keep every k-th row so at most max_points remain.

    Simple, but it can skip short spikes. A smarter method (e.g. LTTB, or min/max per bucket)
    is a good later improvement.
    """
    step = max(1, math.ceil(len(df) / max_points))
    thin = df[columns].iloc[::step]
    return {
        "t": [_num(t, 3) for t in thin.index],
        "series": {c: [_num(v) for v in thin[c]] for c in columns},
    }
