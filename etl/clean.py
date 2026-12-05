"""Data-quality step for raw GPS pings.

Bad rows are never silently dropped: each one goes to a quarantine table with
the reason, so data-quality problems can be counted and traced back.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import haversine_m

MAX_SPEED_MPH = 90.0  # faster than this between pings means a GPS glitch
METERS_PER_MILE = 1609.344


def _quarantine(df: pd.DataFrame, mask: pd.Series, reason: str) -> pd.DataFrame:
    q = df.loc[mask].copy()
    q["reason"] = reason
    return q


def clean_pings(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (clean pings, quarantined pings with a `reason` column)."""
    df = raw.copy()
    bad: list[pd.DataFrame] = []

    df["ts"] = pd.to_datetime(df["ts"], utc=True, errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")

    checks = [
        ("missing_driver", df["driver_id"].isna() | (df["driver_id"].astype(str).str.strip() == "")),
        ("missing_timestamp", df["ts"].isna()),
        ("missing_coordinates", df["lat"].isna() | df["lon"].isna()),
        ("coordinates_out_of_range", (df["lat"].abs() > 90) | (df["lon"].abs() > 180)),
    ]
    for reason, mask in checks:
        bad.append(_quarantine(df, mask, reason))
        df = df.loc[~mask]

    dupes = df.duplicated(subset=["driver_id", "ts"], keep="first")
    bad.append(_quarantine(df, dupes, "duplicate"))
    df = df.loc[~dupes].sort_values(["driver_id", "ts"]).reset_index(drop=True)

    jumps = _gps_jumps(df)
    bad.append(_quarantine(df, jumps, "gps_jump"))
    df = df.loc[~jumps].reset_index(drop=True)

    quarantine = pd.concat(bad, ignore_index=True)
    return df, quarantine


def _gps_jumps(df: pd.DataFrame) -> pd.Series:
    """A ping is a jump if reaching it AND leaving it both need impossible speed.

    Checking both sides flags the single bad point instead of the good point
    right after it.
    """
    same_prev = df["driver_id"].eq(df["driver_id"].shift(1))
    same_next = df["driver_id"].eq(df["driver_id"].shift(-1))

    def mph(lat1, lon1, lat2, lon2, t1, t2):
        meters = haversine_m(lat1, lon1, lat2, lon2)
        hours = (t2 - t1).dt.total_seconds() / 3600
        with np.errstate(divide="ignore", invalid="ignore"):
            return (meters / METERS_PER_MILE) / hours.replace(0, np.nan)

    speed_in = mph(df["lat"].shift(1), df["lon"].shift(1), df["lat"], df["lon"],
                   df["ts"].shift(1), df["ts"])
    speed_out = mph(df["lat"], df["lon"], df["lat"].shift(-1), df["lon"].shift(-1),
                    df["ts"], df["ts"].shift(-1))
    jump = (speed_in > MAX_SPEED_MPH) & (speed_out > MAX_SPEED_MPH) & same_prev & same_next
    return jump.fillna(False).astype(bool)
