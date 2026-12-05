"""Vectorized geospatial helpers (numpy, no GIS dependencies)."""

from __future__ import annotations

import numpy as np
import pandas as pd

EARTH_RADIUS_M = 6_371_000.0


def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters. Works on scalars, arrays or Series."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(x, dtype=float)) for x in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(a))


def assign_facility(pings: pd.DataFrame, facilities: pd.DataFrame, chunk: int = 50_000) -> pd.Series:
    """For each ping, the facility_id whose geofence contains it (nearest wins), else None.

    Computes a (pings x facilities) distance matrix in chunks so memory stays
    flat for any number of pings.
    """
    f_lat = facilities["lat"].to_numpy(float)
    f_lon = facilities["lon"].to_numpy(float)
    f_radius = facilities["geofence_radius_m"].to_numpy(float)
    f_ids = facilities["facility_id"].to_numpy(object)

    out = np.empty(len(pings), dtype=object)
    lat = pings["lat"].to_numpy(float)
    lon = pings["lon"].to_numpy(float)
    for start in range(0, len(pings), chunk):
        sl = slice(start, start + chunk)
        dist = haversine_m(lat[sl, None], lon[sl, None], f_lat[None, :], f_lon[None, :])
        inside = dist <= f_radius[None, :]
        dist = np.where(inside, dist, np.inf)
        nearest = dist.argmin(axis=1)
        hit = inside.any(axis=1)
        out[sl] = np.where(hit, f_ids[nearest], None)
    return pd.Series(out, index=pings.index, name="facility_id", dtype=object)
