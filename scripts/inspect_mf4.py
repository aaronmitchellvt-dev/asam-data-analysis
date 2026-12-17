"""Print what's inside an MF4 (ASAM MDF4) file.

Usage:
    .venv/Scripts/python scripts/inspect_mf4.py data/samples/00002081.MF4
    .venv/Scripts/python scripts/inspect_mf4.py <file> --channels   # also list every channel

Key MDF concepts this script walks through:

* An MDF file is made of **channel groups**. Every channel in a group shares the
  same time base (the "master" channel, usually named "Timestamp" or "time").
  Different groups can be recorded at different rates.
* A file holds either **decoded signals** (EngineSpeed in rpm, VehicleSpeed in
  km/h, ...) or **raw bus frames** ("bus logging"). With raw frames, each sample
  is one CAN message: an ID plus up to 8 data bytes. Turning those bytes into
  physical signals requires a DBC file, which describes the message layout.
* On trucks, CAN traffic usually follows the **SAE J1939** standard. It uses
  29-bit "extended" IDs, and each ID encodes a PGN (Parameter Group Number,
  which says what the message is) plus the source address of the sending ECU.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from asammdf import MDF
from asammdf.blocks import v4_constants as v4

# A few well-known J1939 PGNs, for readability only. Full decoding needs a DBC.
KNOWN_PGNS = {
    0xF001: "EBC1 - brakes",
    0xF002: "ETC1 - transmission",
    0xF003: "EEC2 - accelerator pedal / engine load",
    0xF004: "EEC1 - engine speed / torque",
    0xF005: "ETC2 - transmission gear",
    0xF00A: "EGF1 - engine gas flow",
    0xFEDF: "EEC3 - engine",
    0xFEE5: "HOURS - engine hours",
    0xFEE9: "LFC1 - fuel consumption",
    0xFEEE: "ET1 - engine temperature",
    0xFEEF: "EFL/P1 - engine fluid level / pressure",
    0xFEF1: "CCVS1 - vehicle speed / cruise control",
    0xFEF2: "LFE1 - fuel economy",
    0xFEF5: "AMB - ambient conditions",
    0xFEF6: "IC1 - inlet / exhaust conditions",
    0xFEFC: "DD1 - dash display",
}

BUS_TYPES = {v4.BUS_TYPE_CAN: "CAN", v4.BUS_TYPE_LIN: "LIN", v4.BUS_TYPE_FLEXRAY: "FlexRay",
             v4.BUS_TYPE_ETHERNET: "Ethernet"}


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def j1939_parts(can_id: pd.Series) -> pd.DataFrame:
    """Split 29-bit J1939 CAN IDs into priority, PGN and source address.

    Bit layout of a 29-bit ID:
        [priority:3][EDP:1][DP:1][PF:8][PS:8][SA:8]
    If PF < 240 (a "PDU1" message), PS is a destination address and is NOT part
    of the PGN. If PF >= 240 ("PDU2"), PS is part of the PGN.
    These are vectorized bit operations: numpy applies them to the whole column at
    once, with no Python loop. (pandas Series don't support >>, so we drop to the
    underlying numpy array with .to_numpy().)
    """
    ids = can_id.to_numpy()
    priority = (ids >> 26) & 0x7
    dp = (ids >> 24) & 0x3  # EDP + DP bits
    pf = (ids >> 16) & 0xFF
    ps = (ids >> 8) & 0xFF
    sa = ids & 0xFF
    pgn = (dp << 16) | (pf << 8) | np.where(pf >= 240, ps, 0)
    return pd.DataFrame({"priority": priority, "pgn": pgn, "source_addr": sa},
                        index=can_id.index)


def describe_pgn(pgn: int) -> str:
    if pgn in KNOWN_PGNS:
        return KNOWN_PGNS[pgn]
    if 0xFF00 <= pgn <= 0xFFFF:
        return "Proprietary B (manufacturer specific)"
    return "? (needs DBC)"


def print_file_overview(mdf: MDF, path: Path) -> None:
    section("FILE")
    print(f"path        : {path}")
    print(f"size        : {path.stat().st_size / 1_048_576:.2f} MiB")
    print(f"MDF version : {mdf.version}")
    print(f"start time  : {mdf.header.start_time}  (absolute time the recording began)")


def groups_table(mdf: MDF) -> pd.DataFrame:
    """Build one row per channel group: a first pandas DataFrame."""
    rows = []
    for index, group in enumerate(mdf.groups):
        cg = group.channel_group
        source = cg.acq_source
        rows.append({
            "group": index,
            "name": cg.acq_name or "(unnamed)",
            "bus": BUS_TYPES.get(source.bus_type, "-") if source else "-",
            "is_bus_logging": bool(cg.flags & v4.FLAG_CG_BUS_EVENT),
            "samples": cg.cycles_nr,
            "channels": len(group.channels),
        })
    return pd.DataFrame(rows).set_index("group")


def print_channels(mdf: MDF, groups: pd.DataFrame) -> None:
    section("CHANNELS (per non-empty group)")
    for index in groups.index[groups["samples"] > 0]:
        print(f"\n[group {index}] {groups.loc[index, 'name']}")
        for ch in mdf.groups[index].channels:
            unit = f" [{ch.unit}]" if ch.unit else ""
            print(f"    {ch.name}{unit}")


def print_signal_summary(mdf: MDF, group_index: int) -> None:
    """For decoded-signal groups: basic stats for each numeric channel."""
    df = mdf.get_group(group_index)  # pandas DataFrame indexed by time
    numeric = df.select_dtypes("number")
    if numeric.empty:
        return
    print(f"\n[group {group_index}] {len(df)} samples, "
          f"{df.index[0]:.2f}s -> {df.index[-1]:.2f}s")
    print(numeric.describe().T[["mean", "std", "min", "max"]].round(3).to_string())


def print_can_summary(mdf: MDF, group_index: int, prefix: str) -> None:
    """For raw CAN logging groups: which messages were on the bus, and how often."""
    ids = mdf.get(f"{prefix}.ID", group=group_index)
    ide = mdf.get(f"{prefix}.IDE", group=group_index).samples
    bus = mdf.get(f"{prefix}.BusChannel", group=group_index).samples

    # One row per CAN frame. ids.timestamps is the group's master channel.
    frames = pd.DataFrame({"t": ids.timestamps, "id": ids.samples.astype("int64"),
                           "extended": ide.astype(bool), "bus": bus})
    duration = frames["t"].iloc[-1] - frames["t"].iloc[0]

    print(f"\n[group {group_index}] {prefix}")
    print(f"frames        : {len(frames):,}")
    print(f"duration      : {duration:.1f} s  (timestamps {frames['t'].iloc[0]:.1f} -> {frames['t'].iloc[-1]:.1f})")
    print(f"bus load      : {len(frames) / duration:,.0f} frames/s")
    print(f"bus channels  : {frames['bus'].value_counts().to_dict()}")
    print(f"extended IDs  : {frames['extended'].mean():.0%}  (100% usually means J1939)")
    print(f"unique IDs    : {frames['id'].nunique()}")

    # groupby + agg: the pandas equivalent of SQL GROUP BY ... COUNT(*)
    per_id = (frames.groupby("id")
              .agg(frames=("t", "size"), first_s=("t", "min"), last_s=("t", "max"))
              .sort_values("frames", ascending=False))
    per_id["rate_hz"] = per_id["frames"] / duration

    if frames["extended"].all():
        per_id = per_id.join(j1939_parts(per_id.index.to_series()))
        per_id["pgn_hex"] = per_id["pgn"].map(lambda p: f"0x{p:04X}")
        per_id["meaning"] = per_id["pgn"].map(describe_pgn)
        cols = ["frames", "rate_hz", "pgn", "pgn_hex", "source_addr", "meaning"]
    else:
        cols = ["frames", "rate_hz"]

    per_id.index = per_id.index.map(lambda i: f"0x{i:08X}")
    per_id.index.name = "can_id"
    print("\nTop 20 CAN IDs by frame count:")
    print(per_id[cols].head(20).round(1).to_string())

    if "source_addr" in per_id:
        print("\nFrames per source address (each address is one ECU on the bus):")
        print(per_id.groupby("source_addr")["frames"].sum()
              .sort_values(ascending=False).head(10).to_string())

    print("\nNote: these are raw frames. Turning DataBytes into signals like engine "
          "speed requires a DBC file (mdf.extract_bus_logging).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path)
    parser.add_argument("--channels", action="store_true", help="list every channel")
    args = parser.parse_args()

    pd.set_option("display.width", 140)

    with MDF(args.path) as mdf:
        print_file_overview(mdf, args.path)

        groups = groups_table(mdf)
        section("CHANNEL GROUPS")
        print(groups.to_string())

        if args.channels:
            print_channels(mdf, groups)

        section("DATA SUMMARY (non-empty groups)")
        for index, row in groups[groups["samples"] > 0].iterrows():
            if row["is_bus_logging"] and row["bus"] == "CAN":
                print_can_summary(mdf, index, prefix=row["name"])
            elif row["is_bus_logging"]:
                print(f"\n[group {index}] {row['name']}: {row['bus']} bus logging "
                      f"({row['samples']:,} frames), not summarized")
            else:
                print_signal_summary(mdf, index)


if __name__ == "__main__":
    main()
