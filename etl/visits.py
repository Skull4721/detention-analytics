"""Turn a stream of geofenced pings into facility visits (arrive / depart).

A visit is a run of consecutive pings inside the same facility's geofence.
Rules, all configurable:
  * a GPS blip of up to `max_blip_pings` outside the fence does not split a visit
  * arrival = midpoint between the last ping outside and the first ping inside
    (the truck crossed the fence somewhere in that window); departure likewise
  * runs shorter than `min_visit_minutes` are drive-bys, not stops
  * if the edge gap is long (device off), we use the inside ping and mark the
    visit low-confidence instead of guessing
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class VisitConfig:
    min_visit_minutes: float = 15
    max_blip_pings: int = 1
    max_edge_gap_minutes: float = 15


VISIT_COLUMNS = ["visit_id", "driver_id", "facility_id", "arrival_ts", "departure_ts",
                 "ping_count", "max_gap_minutes", "confidence"]


def _smooth_blips(fac: pd.Series, max_blip: int) -> pd.Series:
    """Fill short None gaps sitting between two pings at the same facility."""
    fac = fac.copy()
    values = fac.tolist()
    n = len(values)
    i = 0
    while i < n:
        if values[i] is None:
            j = i
            while j < n and values[j] is None:
                j += 1
            if 0 < i and j < n and (j - i) <= max_blip and values[i - 1] == values[j]:
                for k in range(i, j):
                    values[k] = values[j]
            i = j
        else:
            i += 1
    return pd.Series(values, index=fac.index, dtype=object)


def detect_visits(pings: pd.DataFrame, cfg: VisitConfig | None = None) -> pd.DataFrame:
    """pings needs columns driver_id, ts (tz-aware), facility_id (None outside fences)."""
    cfg = cfg or VisitConfig()
    visits = []
    for driver_id, g in pings.sort_values(["driver_id", "ts"]).groupby("driver_id", sort=False):
        g = g.reset_index(drop=True)
        fac = _smooth_blips(g["facility_id"].astype(object).where(g["facility_id"].notna(), None),
                            cfg.max_blip_pings)
        run_id = (fac != fac.shift()).cumsum()
        ts = g["ts"]
        for _, idx in fac.groupby(run_id).groups.items():
            first, last = idx.min(), idx.max()
            facility_id = fac.iloc[first]
            if facility_id is None:
                continue

            confidence = "high"
            # Arrival: between previous (outside) ping and first inside ping.
            if first > 0:
                gap = (ts.iloc[first] - ts.iloc[first - 1]).total_seconds() / 60
                if gap <= cfg.max_edge_gap_minutes:
                    arrival = ts.iloc[first - 1] + (ts.iloc[first] - ts.iloc[first - 1]) / 2
                else:
                    arrival, confidence = ts.iloc[first], "low"
            else:
                arrival, confidence = ts.iloc[first], "low"  # was already there when data starts
            # Departure: between last inside ping and next (outside) ping.
            if last < len(g) - 1:
                gap = (ts.iloc[last + 1] - ts.iloc[last]).total_seconds() / 60
                if gap <= cfg.max_edge_gap_minutes:
                    departure = ts.iloc[last] + (ts.iloc[last + 1] - ts.iloc[last]) / 2
                else:
                    departure, confidence = ts.iloc[last], "low"
            else:
                departure, confidence = ts.iloc[last], "low"  # still there when data ends

            minutes = (departure - arrival).total_seconds() / 60
            if minutes < cfg.min_visit_minutes:
                continue
            inside_gaps = ts.iloc[first:last + 1].diff().dt.total_seconds().div(60)
            visits.append({
                "driver_id": driver_id,
                "facility_id": facility_id,
                "arrival_ts": arrival,
                "departure_ts": departure,
                "ping_count": int(last - first + 1),
                "max_gap_minutes": float(inside_gaps.max()) if last > first else 0.0,
                "confidence": confidence,
            })

    df = pd.DataFrame(visits, columns=VISIT_COLUMNS[1:])
    df.insert(0, "visit_id", range(1, len(df) + 1))
    return df
