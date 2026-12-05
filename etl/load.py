"""Load raw CSVs and ETL output into PostgreSQL with COPY (fast bulk load)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pandas as pd

SCHEMA_SQL = Path(__file__).parent / "sql" / "raw_schema.sql"

CSV_TABLES = ["facilities", "customers", "drivers", "loads", "invoices"]


def _copy_frame(cur, table: str, df: pd.DataFrame) -> None:
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="", quoting=csv.QUOTE_MINIMAL)
    buf.seek(0)
    cols = ", ".join(df.columns)
    with cur.copy(f"COPY raw.{table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')") as copy:
        while chunk := buf.read(1 << 20):
            copy.write(chunk)


def load_all(database_url: str, raw_dir: Path, visits: pd.DataFrame, quarantine: pd.DataFrame,
             stats: dict) -> None:
    import psycopg

    url = database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text())
        tables = [*CSV_TABLES, "stop_visits", "ping_quarantine"]
        cur.execute("TRUNCATE " + ", ".join(f"raw.{t}" for t in tables))
        for table in CSV_TABLES:
            _copy_frame(cur, table, pd.read_csv(raw_dir / f"{table}.csv", dtype=str))
        _copy_frame(cur, "stop_visits", visits)
        q = quarantine[["driver_id", "ts", "lat", "lon", "speed_mph", "reason"]].copy()
        _copy_frame(cur, "ping_quarantine", q)
        cur.execute(
            "INSERT INTO raw.etl_runs (raw_pings, clean_pings, quarantined, visits) VALUES (%s, %s, %s, %s)",
            (stats["raw_pings"], stats["clean_pings"], stats["quarantined"], stats["visits"]),
        )
        # psycopg commits on clean exit of the connection block: all or nothing.
