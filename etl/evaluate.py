"""Measure stop-detection accuracy against the generator's ground truth.

Real carriers don't have ground truth; this exists so the project can make an
honest, measured claim about how accurate the geofence logic is.
"""

from __future__ import annotations

import pandas as pd


def evaluate(visits: pd.DataFrame, truth: pd.DataFrame, tolerance_min: float = 10) -> dict:
    truth = truth.copy()
    truth["true_arrival"] = pd.to_datetime(truth["true_arrival"], utc=True)
    truth["true_departure"] = pd.to_datetime(truth["true_departure"], utc=True)

    merged = truth.merge(visits, on=["driver_id", "facility_id"], how="left")
    merged["arr_err"] = (merged["arrival_ts"] - merged["true_arrival"]).dt.total_seconds().abs() / 60
    # Nearest detected visit for each true stop.
    best = merged.sort_values("arr_err").drop_duplicates(["load_id", "stop_type"], keep="first")
    best["dep_err"] = (best["departure_ts"] - best["true_departure"]).dt.total_seconds().abs() / 60
    found = best["arr_err"] <= tolerance_min

    return {
        "true_stops": len(truth),
        "detected_within_tolerance": int(found.sum()),
        "detection_rate": round(float(found.mean()), 4),
        "arrival_mae_min": round(float(best.loc[found, "arr_err"].mean()), 2),
        "departure_mae_min": round(float(best.loc[found, "dep_err"].mean()), 2),
        "dwell_mae_min": round(float(
            ((best["departure_ts"] - best["arrival_ts"]) - (best["true_departure"] - best["true_arrival"]))
            .dt.total_seconds().abs().div(60)[found].mean()
        ), 2),
        "tolerance_min": tolerance_min,
    }
