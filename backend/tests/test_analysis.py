"""Pure processing tests: no database, no Flask. Results are checked against simulation ground truth."""

import numpy as np
import pytest
from asammdf import MDF

from processing import analysis
from processing.mf4_reader import align, channel_stats, read_groups

DT_TRUTH = 0.01


def load(path):
    with MDF(path) as mdf:
        return read_groups(mdf)


@pytest.fixture(scope="module")
def clean_aligned(clean_mf4):
    return align(load(clean_mf4))


@pytest.fixture(scope="module")
def glitchy_aligned(glitchy_mf4):
    return align(load(glitchy_mf4))


def test_reads_all_groups_and_channels(clean_mf4):
    groups = load(clean_mf4)
    assert [g.name for g in groups] == ["Engine", "Vehicle", "FuelAndThermal"]
    stats = {s["name"]: s for s in channel_stats(groups)}
    assert stats["EngineSpeed"]["sample_rate_hz"] == pytest.approx(100)
    assert stats["WheelBasedVehicleSpeed"]["sample_rate_hz"] == pytest.approx(10)
    assert stats["EngineFuelRate"]["unit"] == "L/h"
    assert len(stats) == 7


def test_align_keeps_real_timestamps(clean_mf4):
    groups = load(clean_mf4)
    # Groups start at 0.000, 0.004 and 0.500 s; they must not each be shifted to 0.
    assert [round(g.frame.index[0], 3) for g in groups] == [0.0, 0.004, 0.5]


def test_distance_and_fuel_match_truth(clean_aligned, truth):
    metrics = analysis.compute_metrics(clean_aligned)
    true_km = (truth["WheelBasedVehicleSpeed"] / 3.6 * DT_TRUTH).sum() / 1000
    true_fuel = (truth["EngineFuelRate"] * DT_TRUTH / 3600).sum()
    assert metrics["distance_km"] == pytest.approx(true_km, rel=0.005)
    assert metrics["fuel_used_l"] == pytest.approx(true_fuel, rel=0.01)
    assert metrics["duration_s"] == pytest.approx(truth.index[-1], abs=1)


def test_glitches_are_cleaned(glitchy_aligned, truth):
    assert glitchy_aligned["WheelBasedVehicleSpeed"].max() < 100
    assert glitchy_aligned["EngineSpeed"].max() < 2000
    # The 8 s fuel dropout is interpolated, so the total stays close to the truth
    metrics = analysis.compute_metrics(glitchy_aligned)
    true_fuel = (truth["EngineFuelRate"] * DT_TRUTH / 3600).sum()
    assert metrics["fuel_used_l"] == pytest.approx(true_fuel, rel=0.02)


def test_detects_both_harsh_brakes(clean_aligned):
    events = analysis.detect_harsh_braking(clean_aligned["WheelBasedVehicleSpeed"])
    starts = [e["start_s"] for e in events]
    assert len(events) == 2
    assert starts[0] == pytest.approx(195, abs=3)     # sudden stop in the city
    assert starts[1] == pytest.approx(855, abs=3)     # emergency brake on the highway
    assert all(e["min_accel_mps2"] < -2.5 for e in events)


def test_time_in_bands_adds_up(clean_aligned):
    bands = analysis.time_in_bands(clean_aligned["WheelBasedVehicleSpeed"], *analysis.SPEED_BANDS)
    assert [b["band"] for b in bands] == analysis.SPEED_BANDS[1]
    assert sum(b["pct"] for b in bands) == pytest.approx(100, abs=0.5)


def test_gear_usage_matches_truth(clean_aligned, truth):
    usage = {g["gear"]: g["seconds"] for g in analysis.gear_usage(clean_aligned)}
    true_seconds = truth["TransCurrentGear"].value_counts() * DT_TRUTH
    for gear, seconds in true_seconds.items():
        assert usage[int(gear)] == pytest.approx(seconds, abs=3)


def test_analyze_skips_missing_signals(clean_aligned):
    only_rpm = clean_aligned[["EngineSpeed"]]
    results = analysis.analyze(only_rpm)
    assert set(results) == {"metrics", "rpm_bands"}
    assert "distance_km" not in results["metrics"]


def test_downsample_limits_points_and_is_json_safe(clean_aligned):
    data = analysis.downsample(clean_aligned, ["EngineSpeed", "EngineFuelRate"], max_points=500)
    assert len(data["t"]) <= 500
    assert len(data["series"]["EngineSpeed"]) == len(data["t"])
    values = data["series"]["EngineFuelRate"]
    assert all(v is None or np.isfinite(v) for v in values)    # NaN became None
