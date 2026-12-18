"""Read an MF4 file into clean pandas data (prototyped in notebooks/02_analysis.ipynb)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from asammdf import MDF
from asammdf.blocks import v4_constants as v4

# J1939 sends 0xFFFF (after scaling: values above the valid max) to mean "not available".
NOT_AVAILABLE_ABOVE = {
    "WheelBasedVehicleSpeed": 250.996,
    "EngineSpeed": 8031.875,
}


class UnsupportedFileError(Exception):
    """The file is valid MF4 but holds nothing we can analyze yet."""


@dataclass
class GroupData:
    name: str
    frame: pd.DataFrame                  # index: absolute time in s; one column per numeric channel
    units: dict[str, str] = field(default_factory=dict)


def read_groups(mdf: MDF) -> list[GroupData]:
    """Load every non-empty channel group with decoded numeric signals, cleaned.

    Raw bus-logging groups (CAN frames that still need a DBC) are skipped. If nothing else
    is left, the file is rejected with a clear message.
    """
    groups: list[GroupData] = []
    seen: set[str] = set()
    bus_logging_found = False

    for index, group in enumerate(mdf.groups):
        cg = group.channel_group
        if cg.cycles_nr == 0:
            continue
        if cg.flags & v4.FLAG_CG_BUS_EVENT:
            bus_logging_found = True
            continue

        name = cg.acq_name or f"group_{index}"
        # time_from_zero=False keeps real timestamps. The default shifts *each* group to its own
        # t=0, which misaligns groups that started at different times.
        frame = mdf.get_group(index, time_from_zero=False).select_dtypes("number")
        if frame.empty:
            continue
        units = {ch.name: ch.unit for ch in group.channels if ch.name in frame.columns}

        # Channel names must be unique across groups once we merge them into one table.
        renames = {c: f"{c} ({name})" for c in frame.columns if c in seen}
        frame = frame.rename(columns=renames)
        units = {renames.get(k, k): v for k, v in units.items()}
        seen.update(frame.columns)

        for col, limit in NOT_AVAILABLE_ABOVE.items():
            if col in frame:
                frame[col] = frame[col].mask(frame[col] > limit)

        groups.append(GroupData(name=name, frame=frame.astype("float64"), units=units))

    if not groups:
        if bus_logging_found:
            raise UnsupportedFileError(
                "This file contains raw CAN bus frames. Decoding them needs a DBC file, "
                "which isn't supported yet. Upload a file with decoded signals.")
        raise UnsupportedFileError("No numeric signals found in this file.")
    return groups


def channel_stats(groups: list[GroupData]) -> list[dict]:
    """One summary row per channel, computed at the channel's native rate."""
    rows = []
    for group in groups:
        period = group.frame.index.to_series().diff().median()
        rate = round(1 / period, 3) if period and period > 0 else None
        for col in group.frame.columns:
            values = group.frame[col]
            rows.append({
                "name": col,
                "unit": group.units.get(col) or None,
                "group_name": group.name,
                "sample_count": int(values.count()),
                "sample_rate_hz": rate,
                "min": values.min(), "max": values.max(),
                "mean": values.mean(), "std": values.std(),
            })
    return rows


def align(groups: list[GroupData], raster: float = 0.1, max_fill_s: float = 10.0) -> pd.DataFrame:
    """Put all groups on one regular time grid starting at t=0.

    merge_asof takes, for each grid time, the last sample each ECU sent, but only if it is
    recent enough (tolerance). Older than that means a dropout, which becomes NaN. Short NaN runs
    are then interpolated; longer ones stay NaN so gaps remain visible.
    """
    start = min(g.frame.index[0] for g in groups)
    end = max(g.frame.index[-1] for g in groups)
    grid = pd.DataFrame({"t": start + np.arange(0, end - start + raster / 2, raster)})

    aligned = grid
    for group in groups:
        period = group.frame.index.to_series().diff().median()
        right = group.frame.dropna(how="all").reset_index(names="t")
        aligned = pd.merge_asof(aligned, right, on="t", direction="backward",
                                tolerance=1.5 * period if period > 0 else None)

    aligned["t"] = (aligned["t"] - start).round(6)
    aligned = aligned.set_index("t")
    return aligned.interpolate(method="index", limit=int(max_fill_s / raster),
                               limit_area="inside")
