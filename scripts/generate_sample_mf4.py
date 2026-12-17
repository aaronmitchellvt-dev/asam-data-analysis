"""Generate a simulated truck drive as an MF4 file with *decoded* signals.

Unlike a raw CAN log, this file needs no DBC: every channel is already a physical
value with a unit, like the files a measurement tool (e.g. CANape, INCA) writes.

Usage:
    .venv/Scripts/python scripts/generate_sample_mf4.py                       # mixed route
    .venv/Scripts/python scripts/generate_sample_mf4.py --route highway --mass 40000 --seed 7
    .venv/Scripts/python scripts/generate_sample_mf4.py --no-glitches -o data/samples/clean.mf4

How it works:
1. `simulate_drive()` runs a simple longitudinal physics model at 100 Hz. The truck follows
   a target-speed profile (the "route"); engine power, gear shifts, pedal positions,
   fuel rate and coolant temperature all follow from the physics. That keeps the
   signals consistent with each other (e.g. rpm / speed really does reveal the gear).
2. `to_mdf()` samples that "ground truth" like real ECUs would broadcast it: engine data
   at 100 Hz, vehicle data at 10 Hz, fuel and thermal data at 1 Hz. Each rate is its own channel
   group, so the file is multi-rate and needs resampling, just like real data.
3. Optional glitches (on by default) add realistic data-quality problems to practice
   cleaning: J1939 "not available" values and a logging dropout.

The ground-truth DataFrame is also what tests compare analysis results against.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from asammdf import MDF, Signal

# --- Vehicle model (a generic loaded 12-speed tractor-trailer) ---------------------------
DT = 0.01                    # simulation step: 100 Hz
G = 9.81
AIR_DENSITY = 1.2            # kg/m^3
DRAG_AREA = 6.0              # Cd * frontal area, m^2
ROLLING_RESISTANCE = 0.006
TIRE_RADIUS = 0.52           # m
AXLE_RATIO = 2.64
GEAR_RATIOS = [14.94, 11.73, 9.04, 7.09, 5.54, 4.35, 3.44, 2.70, 2.08, 1.63, 1.27, 1.00]
START_GEAR = 3               # trucks usually pull away in 2nd-4th
IDLE_RPM = 600
CLUTCH_SLIP_RPM = 800        # engine rpm floor while the clutch slips during launch
UPSHIFT_RPM = 1450
DOWNSHIFT_RPM = 950
MIN_SHIFT_INTERVAL = 1.5     # s, stops gear hunting
MAX_POWER_W = 330_000
DRIVETRAIN_EFF = 0.92
MAX_ACCEL = 0.6              # m/s^2, comfortable for a loaded truck
IDLE_FUEL_LPH = 2.0
BSFC_KG_PER_KWH = 0.21       # brake-specific fuel consumption of a modern diesel
DIESEL_KG_PER_L = 0.835

# J1939 reserves the top raw values: 0xFFFF on a 16-bit signal means "not available".
SPEED_NOT_AVAILABLE = 0xFFFF / 256      # 255.996 km/h
RPM_NOT_AVAILABLE = 0xFFFF * 0.125      # 8191.875 rpm


@dataclass(frozen=True)
class Segment:
    duration_s: float
    target_kmh: float
    grade_pct: float = 0.0
    decel_mps2: float = 1.0   # braking limit while reaching the target; > 2.5 is a harsh brake


ROUTES: dict[str, list[Segment]] = {
    # About 16 minutes: cold-start idle, city stop-and-go with one sudden stop, highway, a
    # hill climb and descent, an emergency brake, then back to idle.
    "mixed": [
        Segment(40, 0), Segment(70, 40), Segment(25, 0), Segment(60, 50),
        Segment(20, 0, decel_mps2=3.2), Segment(10, 0), Segment(40, 30), Segment(20, 0),
        Segment(90, 70), Segment(300, 85), Segment(120, 85, grade_pct=4.0),
        Segment(60, 85, grade_pct=-2.5), Segment(6, 40, decel_mps2=4.0), Segment(60, 60),
        Segment(40, 0), Segment(30, 0),
    ],
    "city": [
        Segment(30, 0), *[s for _ in range(5) for s in (Segment(60, 45), Segment(25, 0))],
        Segment(60, 45), Segment(15, 0, decel_mps2=3.0), Segment(30, 0),
    ],
    "highway": [
        Segment(30, 0), Segment(120, 80), Segment(600, 88), Segment(180, 88, grade_pct=3.0),
        Segment(120, 88, grade_pct=-2.0), Segment(60, 0), Segment(20, 0),
    ],
}


def simulate_drive(route: str = "mixed", mass_kg: float = 36_000, seed: int = 0) -> pd.DataFrame:
    """Run the physics model; return 100 Hz ground truth indexed by time in seconds."""
    rng = np.random.default_rng(seed)
    segments = ROUTES[route]

    # Expand the route into per-step arrays: target speed, grade, decel limit.
    steps = [round(s.duration_s / DT) for s in segments]
    target = np.repeat([s.target_kmh / 3.6 for s in segments], steps)
    grade = np.repeat([s.grade_pct / 100 for s in segments], steps)
    decel_limit = np.repeat([s.decel_mps2 for s in segments], steps)
    n = len(target)

    out = {k: np.zeros(n) for k in
           ("speed", "accel", "rpm", "gear", "pedal", "brake", "fuel", "coolant")}
    v, gear, last_shift, coolant = 0.0, 0, -10.0, 30.0
    wheel_rpm_per_mps = 60 / (2 * np.pi * TIRE_RADIUS) * AXLE_RATIO

    # A Python loop because each step depends on the previous one (speed, gear state).
    for i in range(n):
        t = i * DT
        theta = np.arctan(grade[i])
        resist = (0.5 * AIR_DENSITY * DRAG_AREA * v * v
                  + ROLLING_RESISTANCE * mass_kg * G * np.cos(theta)
                  + mass_kg * G * np.sin(theta))

        # Desired acceleration toward the target, limited by comfort, brakes and engine power.
        a = np.clip((target[i] - v) / 3.0, -decel_limit[i], MAX_ACCEL)
        if a > 0 or (a * mass_kg + resist) > 0:
            power_limited = (MAX_POWER_W * DRIVETRAIN_EFF / max(v, 1.0) - resist) / mass_kg
            a = min(a, power_limited)
        v = max(v + a * DT, 0.0)
        tractive = mass_kg * a + resist          # force the drivetrain (+) or brakes (-) supply

        # Gear and engine speed
        if v < 0.5 and target[i] == 0:
            gear, rpm = 0, IDLE_RPM              # stopped in neutral
        else:
            if gear == 0:
                gear, last_shift = START_GEAR, t
            rpm = v * wheel_rpm_per_mps * GEAR_RATIOS[gear - 1]
            if t - last_shift > MIN_SHIFT_INTERVAL:
                if rpm > UPSHIFT_RPM and gear < len(GEAR_RATIOS):
                    gear, last_shift = gear + 1, t
                elif rpm < DOWNSHIFT_RPM and gear > START_GEAR:
                    gear, last_shift = gear - 1, t
                rpm = v * wheel_rpm_per_mps * GEAR_RATIOS[gear - 1]
            rpm = max(rpm, CLUTCH_SLIP_RPM)

        # Engine power -> pedal and fuel. Coasting in gear means fuel cut-off (no fuel at all).
        engine_power = max(tractive, 0.0) * v / DRIVETRAIN_EFF
        pedal = min(engine_power / MAX_POWER_W * 100, 100.0)
        brake = min(max(-tractive, 0.0) / (mass_kg * 5.0) * 100, 100.0)
        if engine_power > 0:
            fuel = IDLE_FUEL_LPH + engine_power / 1000 * BSFC_KG_PER_KWH / DIESEL_KG_PER_L
        elif gear > 0 and v > 2:
            fuel = 0.0
        else:
            fuel = IDLE_FUEL_LPH

        # Coolant warms toward the thermostat temperature, a little higher under load.
        coolant_target = min(85 + 0.1 * fuel, 95)
        coolant += (coolant_target - coolant) * DT / (240 if coolant < coolant_target else 60)

        for key, value in (("speed", v * 3.6), ("accel", a), ("rpm", rpm), ("gear", gear),
                           ("pedal", pedal), ("brake", brake), ("fuel", fuel),
                           ("coolant", coolant)):
            out[key][i] = value

    # Sensor noise (vectorized, applied after the simulation)
    out["rpm"] += rng.normal(0, 4, n) * (out["rpm"] > 0)
    out["speed"] = np.clip(out["speed"] + rng.normal(0, 0.05, n) * (out["speed"] > 0.5), 0, None)
    out["fuel"] *= 1 + rng.normal(0, 0.015, n)
    out["coolant"] += rng.normal(0, 0.1, n)

    truth = pd.DataFrame({
        "EngineSpeed": out["rpm"], "AccelPedalPos": out["pedal"],
        "WheelBasedVehicleSpeed": out["speed"], "BrakePedalPos": out["brake"],
        "TransCurrentGear": out["gear"].astype(np.uint8),
        "EngineFuelRate": out["fuel"], "EngineCoolantTemp": out["coolant"],
        "accel_mps2": out["accel"], "grade_pct": grade * 100,
    }, index=pd.Index(np.arange(n) * DT, name="t"))
    return truth


# Channel groups as the ECUs would broadcast them: (group name, rate in Hz, time offset, channels)
GROUPS = [
    ("Engine", 100, 0.000, {"EngineSpeed": "rpm", "AccelPedalPos": "%"}),
    ("Vehicle", 10, 0.004, {"WheelBasedVehicleSpeed": "km/h", "BrakePedalPos": "%",
                            "TransCurrentGear": ""}),
    ("FuelAndThermal", 1, 0.500, {"EngineFuelRate": "L/h", "EngineCoolantTemp": "°C"}),
]


def to_mdf(truth: pd.DataFrame, *, glitches: bool = True, seed: int = 0,
           start_time: datetime | None = None, comment: str = "") -> MDF:
    """Sample the ground truth into a multi-rate MDF, optionally adding data glitches."""
    rng = np.random.default_rng(seed + 1)
    mdf = MDF(version="4.10")
    mdf.header.start_time = start_time or datetime(2026, 3, 14, 8, 0, tzinfo=timezone.utc)
    mdf.header.comment = comment

    for group_name, rate_hz, offset, channels in GROUPS:
        step = round(1 / rate_hz / DT)
        first = round(offset / DT)                      # first simulation step to sample
        sampled = truth.iloc[first::step]
        timestamps = sampled.index.to_numpy() + (offset - first * DT)  # sub-step remainder
        keep = np.ones(len(sampled), dtype=bool)

        values = {name: sampled[name].to_numpy().copy() for name in channels}
        if glitches:
            if group_name == "Vehicle":
                # Three single samples where the speed sensor reported "not available"
                values["WheelBasedVehicleSpeed"][rng.choice(len(sampled), 3, replace=False)] = (
                    SPEED_NOT_AVAILABLE)
            elif group_name == "Engine":
                values["EngineSpeed"][rng.integers(len(sampled))] = RPM_NOT_AVAILABLE
            elif group_name == "FuelAndThermal":
                # The logger missed 8 s of this ECU's messages: timestamps simply jump.
                gap_start = rng.integers(200, len(sampled) - 200)
                keep[gap_start:gap_start + 8] = False

        signals = [Signal(samples=values[name][keep], timestamps=timestamps[keep],
                          name=name, unit=unit)
                   for name, unit in channels.items()]
        mdf.append(signals, acq_name=group_name, comment=f"{group_name} ECU ({rate_hz} Hz)")
    return mdf


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--route", choices=ROUTES, default="mixed")
    parser.add_argument("--mass", type=float, default=36_000, help="vehicle mass in kg")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-glitches", action="store_true", help="write clean data only")
    parser.add_argument("-o", "--output", type=Path,
                        help="default: data/samples/sim_<route>.mf4")
    args = parser.parse_args()

    output = args.output or Path("data/samples") / f"sim_{args.route}.mf4"
    output.parent.mkdir(parents=True, exist_ok=True)

    truth = simulate_drive(args.route, args.mass, args.seed)
    comment = (f"Simulated drive. route={args.route} mass_kg={args.mass:.0f} seed={args.seed} "
               f"glitches={not args.no_glitches}")
    with to_mdf(truth, glitches=not args.no_glitches, seed=args.seed, comment=comment) as mdf:
        mdf.save(output, overwrite=True)

    distance_km = (truth["WheelBasedVehicleSpeed"] / 3.6 * DT).sum() / 1000
    fuel_l = (truth["EngineFuelRate"] * DT / 3600).sum()
    print(f"wrote {output}  ({output.stat().st_size / 1e6:.1f} MB)")
    print(f"duration {truth.index[-1]:.0f} s | distance {distance_km:.2f} km | "
          f"fuel {fuel_l:.2f} L | {fuel_l / distance_km * 100:.1f} L/100km")


if __name__ == "__main__":
    main()
