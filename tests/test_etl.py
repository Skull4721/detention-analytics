import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "generator")]

from etl.clean import clean_pings  # noqa: E402
from etl.geo import assign_facility, haversine_m  # noqa: E402
from etl.pipeline import run  # noqa: E402
from etl.visits import detect_visits  # noqa: E402

T0 = pd.Timestamp("2026-09-01T08:00:00Z")
FAC = pd.DataFrame([
    {"facility_id": "S001", "lat": 44.0, "lon": -103.0, "geofence_radius_m": 400},
    {"facility_id": "R001", "lat": 45.0, "lon": -100.0, "geofence_radius_m": 300},
])
INSIDE = (44.0005, -103.0005)  # ~70 m from S001
OUTSIDE = (44.05, -103.05)  # several km away


def pings(points, driver="D1", start=T0, step_min=5):
    return pd.DataFrame([
        {"driver_id": driver, "ts": start + pd.Timedelta(minutes=step_min * i),
         "lat": p[0], "lon": p[1], "speed_mph": 0.0}
        for i, p in enumerate(points)
    ])


# ------------------------------------------------------------------ geo
def test_haversine_known_distance():
    # One degree of latitude is ~111.2 km.
    assert haversine_m(44, -103, 45, -103) == pytest.approx(111_195, rel=1e-3)


def test_assign_facility_inside_outside_nearest():
    df = pd.DataFrame({"lat": [INSIDE[0], OUTSIDE[0], 45.0], "lon": [INSIDE[1], OUTSIDE[1], -100.0]})
    assert assign_facility(df, FAC, chunk=2).tolist() == ["S001", None, "R001"]


# ---------------------------------------------------------------- clean
def test_clean_quarantines_each_problem_with_a_reason():
    raw = pings([OUTSIDE] * 6).astype({"ts": object})
    raw["ts"] = raw["ts"].astype(str)
    raw.loc[1, "ts"] = ""  # missing timestamp
    raw.loc[2, ["lat", "lon"]] = [None, None]  # lost GPS fix
    raw = pd.concat([raw, raw.iloc[[3]]], ignore_index=True)  # duplicate
    raw.loc[4, "lat"] = OUTSIDE[0] + 5  # GPS jump (~550 km in 5 minutes)

    clean, quarantine = clean_pings(raw)
    assert sorted(quarantine["reason"]) == [
        "duplicate", "gps_jump", "missing_coordinates", "missing_timestamp"]
    assert len(clean) == 3
    assert clean["ts"].is_monotonic_increasing


def test_jump_detection_keeps_the_good_point_after_a_real_gap():
    # A long gap followed by a far-away point is a real drive, not a glitch.
    raw = pings([OUTSIDE, OUTSIDE, (45.0, -100.0), (45.0, -100.0)], step_min=300)
    raw["ts"] = raw["ts"].astype(str)
    clean, quarantine = clean_pings(raw)
    assert len(quarantine) == 0 and len(clean) == 4


# --------------------------------------------------------------- visits
def visits_for(points, cfg=None):
    df = pings(points)
    df["facility_id"] = assign_facility(df, FAC)
    return detect_visits(df, cfg)


def test_simple_visit_uses_midpoints():
    v = visits_for([OUTSIDE, OUTSIDE] + [INSIDE] * 12 + [OUTSIDE])
    assert len(v) == 1
    row = v.iloc[0]
    assert row.facility_id == "S001"
    assert row.arrival_ts == T0 + pd.Timedelta(minutes=7.5)  # between ping 1 (5m) and ping 2 (10m)
    assert row.departure_ts == T0 + pd.Timedelta(minutes=67.5)
    assert row.confidence == "high"


def test_single_gps_blip_does_not_split_visit():
    v = visits_for([OUTSIDE] + [INSIDE] * 5 + [OUTSIDE] + [INSIDE] * 5 + [OUTSIDE])
    assert len(v) == 1
    assert v.iloc[0].ping_count == 11


def test_two_pings_outside_does_split():
    v = visits_for([OUTSIDE] + [INSIDE] * 5 + [OUTSIDE, OUTSIDE] + [INSIDE] * 5 + [OUTSIDE])
    assert len(v) == 2


def test_drive_by_is_ignored():
    assert visits_for([OUTSIDE, INSIDE, INSIDE, OUTSIDE]).empty  # 10 minutes < 15


def test_visit_at_end_of_data_is_low_confidence():
    v = visits_for([OUTSIDE] + [INSIDE] * 6)
    assert v.iloc[0].confidence == "low"


def test_device_off_gap_is_low_confidence():
    df = pings([OUTSIDE] + [INSIDE] * 6 + [OUTSIDE])
    df.loc[7, "ts"] = df.loc[6, "ts"] + pd.Timedelta(hours=2)  # no pings for 2h at departure
    df["facility_id"] = assign_facility(df, FAC)
    v = detect_visits(df)
    assert v.iloc[0].confidence == "low"
    assert v.iloc[0].departure_ts == df.loc[6, "ts"]  # don't guess inside the gap


# ----------------------------------------------------------- end to end
def test_pipeline_end_to_end_meets_accuracy_bar(tmp_path):
    from generate import simulate

    raw = tmp_path / "raw"
    simulate(drivers=4, days=10, seed=7, out=raw)
    stats = run(raw, tmp_path / "processed", database_url=None)

    assert stats["quarantined"] > 0  # the generator injects dirty data
    acc = stats["accuracy"]
    assert acc["detection_rate"] >= 0.98
    assert acc["arrival_mae_min"] <= 5
    assert acc["dwell_mae_min"] <= 5
    assert (tmp_path / "processed" / "stop_visits.csv").exists()
