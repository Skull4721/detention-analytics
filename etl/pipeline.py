"""ETL entry point: raw CSVs -> cleaned pings -> facility visits -> Postgres.

  python -m etl.pipeline --raw data/raw --out data/processed
  python -m etl.pipeline --raw data/raw --database-url postgresql://...   # also load

The heavy geospatial work happens here in Python; all business logic about
appointments, free time and billing happens downstream in dbt (SQL).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from .clean import clean_pings
from .evaluate import evaluate
from .geo import assign_facility
from .visits import VisitConfig, detect_visits


def log(msg: str, **fields) -> None:
    print(json.dumps({"msg": msg, **fields}, default=str), flush=True)


def run(raw_dir: Path, out_dir: Path | None, database_url: str | None) -> dict:
    started = time.perf_counter()
    facilities = pd.read_csv(raw_dir / "facilities.csv")
    raw_pings = pd.read_csv(raw_dir / "gps_pings.csv", dtype={"driver_id": "string"},
                            keep_default_na=True)
    log("extracted", pings=len(raw_pings), facilities=len(facilities))

    pings, quarantine = clean_pings(raw_pings)
    log("cleaned", kept=len(pings), quarantined=len(quarantine),
        by_reason=quarantine["reason"].value_counts().to_dict())

    pings["facility_id"] = assign_facility(pings, facilities)
    log("geofenced", pings_inside_facilities=int(pings["facility_id"].notna().sum()))

    visits = detect_visits(pings, VisitConfig())
    log("visits_detected", visits=len(visits),
        low_confidence=int((visits["confidence"] == "low").sum()))

    stats: dict = {
        "raw_pings": len(raw_pings),
        "clean_pings": len(pings),
        "quarantined": len(quarantine),
        "visits": len(visits),
    }
    truth_file = raw_dir / "truth_stops.csv"
    if truth_file.exists():
        stats["accuracy"] = evaluate(visits, pd.read_csv(truth_file))
        log("accuracy_vs_ground_truth", **stats["accuracy"])

    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        visits.to_csv(out_dir / "stop_visits.csv", index=False)
        quarantine.to_csv(out_dir / "ping_quarantine.csv", index=False)
        (out_dir / "etl_stats.json").write_text(json.dumps(stats, indent=2))

    if database_url:
        from .load import load_all

        load_all(database_url, raw_dir, visits, quarantine, stats)
        log("loaded_to_postgres")

    stats["seconds"] = round(time.perf_counter() - started, 1)
    log("done", seconds=stats["seconds"])
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--out", type=Path, default=Path("data/processed"))
    p.add_argument("--database-url", help="postgresql://user:pass@host:5432/db (also env DATABASE_URL)")
    args = p.parse_args()
    import os

    run(args.raw, args.out, args.database_url or os.environ.get("DATABASE_URL"))


if __name__ == "__main__":
    main()
