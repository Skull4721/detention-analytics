# Detention & Dock-Time Analytics

An analytics pipeline that turns raw truck GPS pings into an answer to two questions every carrier has:

1. **Which shippers and receivers keep our trucks waiting, and how badly?**
2. **How much detention do customers owe us that we never invoiced?**

![Dashboard](docs/dashboard.png)

Python does the geospatial work (cleaning pings, geofencing, detecting arrivals and departures). dbt models the warehouse in PostgreSQL (a star schema, contract-aware billing rules, and data-quality tests). Streamlit shows the results.

## The problem

Detention is the fee a shipper or receiver owes when they hold a truck past the free time in the contract (often 2 hours). Drivers lose hours at slow docks, but carriers routinely fail to bill for it because nobody has reliable arrival and departure times. Those times are already sitting in ELD GPS data, though. This project pulls them out, applies each customer's contract terms, and compares what's **owed** with what was actually **invoiced**.

## Architecture

```mermaid
flowchart LR
    G["generator/<br/>synthetic fleet data"] --> R[(raw CSVs<br/>pings, loads,<br/>facilities, invoices)]
    R --> C["etl.clean<br/>quarantine bad pings"]
    C --> GF["etl.geo<br/>vectorized geofencing"]
    GF --> V["etl.visits<br/>arrival / departure detection"]
    V --> PG[("PostgreSQL<br/>raw schema<br/>(COPY bulk load)")]
    PG --> DBT["dbt<br/>staging → intermediate → marts<br/>+ data tests"]
    S[seeds/detention_terms.csv<br/>contract terms per customer] --> DBT
    DBT --> M[(marts schema)]
    M --> D[Streamlit dashboard]
```

### Warehouse (star schema)

```mermaid
erDiagram
    fct_stops }o--|| dim_facility : at
    fct_stops }o--|| dim_driver : "driven by"
    fct_stops }o--|| dim_customer : "billed to"
    fct_stops }o--|| dim_date : on
    fct_stops {
        text stop_id PK
        timestamptz appt_ts
        timestamptz arrival_ts
        timestamptz departure_ts
        numeric dwell_minutes
        bool arrived_late
        numeric billable_minutes
        numeric detention_owed
        numeric detention_billed
        numeric detention_unbilled
    }
```

| Layer | Models | What happens |
|---|---|---|
| `raw` | written by `etl/load.py` | Facilities, loads, invoices, detected visits, quarantined pings, ETL run stats |
| `staging` | `stg_*` (views) | Rename, cast, light cleanup |
| `intermediate` | `int_load_stops`, `int_stops_matched` | Unpivot loads into stops; match each stop to the nearest GPS visit with `row_number()` |
| `marts` | `fct_stops`, `dim_*`, `mart_*` (tables) | Billing rules, facility scorecard, weekly trend, customer capture rate, pipeline health |

## How detention is calculated

For each stop, using the customer's terms from `dbt/seeds/detention_terms.csv`:

1. **Dwell** = departure − arrival (from GPS).
2. The **clock starts** at the later of arrival or appointment (showing up early doesn't start the clock).
3. **Late arrival** (more than 15 minutes after the appointment) voids detention if that customer's contract says so.
4. **Billable** = time on the clock − free time, rounded **down** to the contract's billing increment (15, 30 or 60 minutes).
5. **Owed** = billable hours × the customer's hourly rate. **Unbilled** = owed − invoiced.

## SQL worth pointing at in an interview

- **Stop matching** (`int_stops_matched.sql`): a ranged join plus `row_number() over (partition by stop order by abs(arrival − appointment))` picks the right visit when a driver hits the same dock more than once. A test guarantees no visit is counted for two stops.
- **Facility scorecard** (`mart_facility_scorecard.sql`): `percentile_cont` for median and p90 dwell, `dense_rank()` for ranking, and a running-sum window for a Pareto view ("these N docks cause 80% of detention").
- **Weekly trend** (`mart_weekly_detention.sql`): a 4-week rolling average with `rows between 3 preceding and current row`.

## Data quality (the standout feature)

Bad data fails the build before it reaches a dashboard:

- **The ETL quarantines, it never silently drops.** Missing timestamps, missing coordinates, duplicates and GPS jumps (a point that would need >90 mph to reach *and* leave) go to `raw.ping_quarantine` with a reason.
- **dbt tests run on every model** (`dbt build`): unique/not-null keys, relationship tests between facts and dimensions, accepted values, and a custom `accepted_range` generic test (dwell 0–72 h, no negative money).
- **Business-rule tests** in `dbt/tests/`: billable time never exceeds dwell, late arrivals are never billed when the contract voids them, and every departure is after its arrival.
- **Pipeline SLAs:** the build fails if fewer than 95% of planned stops match GPS, or if more than 5% of raw pings were quarantined (usually a sign the upstream export changed).
- **CI runs the whole thing** against a real Postgres on every push: generate → ETL → `dbt seed` → `dbt build` → a summary of the top facilities in the job summary, with the dbt docs site uploaded as an artifact.

## Measured accuracy

The generator writes ground-truth arrival and departure times (`truth_stops.csv`) that the pipeline never uses, so stop detection can be scored honestly. On the default dataset (25 drivers, 60 days, about 423,000 pings):

| Metric | Result |
|---|---|
| Raw pings quarantined | 3,549 (0.8%) |
| True stops detected within 10 min | 2,842 / 2,842 (100%) |
| Mean arrival-time error | 2.5 min |
| Mean dwell-time error | 2.7 min |

This is synthetic data with 5-minute pings and clean geofences, so real ELD data will be noisier. The test suite enforces ≥98% detection and ≤5 min mean error so a regression can't slip in.

## Results on the simulated fleet

From the default run (25 trucks, 60 days, 2,842 stops). The data is synthetic, so treat these as a demonstration, not industry figures:

| | |
|---|---|
| Detention owed under contract terms | **$85,124** (1,335 billable hours) |
| Actually invoiced | $41,306 (49%) |
| **Left on the table** | **$43,818** |
| Facilities causing ~80% of detention | 8 of 40 |
| Worst dock | Red River Produce: median dwell 355 min, detention on 90% of stops |

The SQL billing logic was cross-checked against an independent pandas calculation, and the totals match to the dollar.

## Proof the data tests work

`dbt build` runs **75 steps (1 seed, 18 models, 56 data tests)**, and all pass on clean data. To prove they actually catch problems, two bad rows were planted in `raw.stop_visits` (a departure before arrival, and a 5,000-minute stay). The build failed on `assert_departure_after_arrival` and `accepted_range(visit_minutes)`, and dbt **skipped all 31 downstream models and tests**, so the bad data never reached the marts or the dashboard.

## Run it

Requires Python 3.11+ and Docker.

```bash
python -m venv .venv && source .venv/bin/activate
make install        # pip install -r requirements-dev.txt
make db             # Postgres in Docker
make pipeline       # generate data → ETL → dbt seed + build (with tests)
make dashboard      # http://localhost:8501
make docs           # dbt lineage graph at http://localhost:8080
make test           # Python unit tests
```

The `analytics`/`analytics` database login is a local development default for the Docker container only.

Change the volume with `make pipeline DRIVERS=50 DAYS=90`.

## Repo layout

```
generator/generate.py      synthetic fleet: facilities, loads, GPS pings, invoices, ground truth
etl/clean.py               ping validation + quarantine
etl/geo.py                 vectorized haversine + geofence assignment
etl/visits.py              arrival/departure detection
etl/evaluate.py            accuracy vs ground truth
etl/load.py                Postgres COPY bulk load
dbt/                       models, seeds (contract terms), macros (generic tests), singular tests
dashboard/app.py           Streamlit
tests/                     pytest
```

## Resume numbers

Fill these in from your own run: ETL stats are in `data/processed/etl_stats.json`, and the dbt test count is printed at the end of `dbt build`. Dollar figures come from `marts.mart_customer_detention`. Because the data is synthetic, describe those as "on a simulated 25-truck fleet".

## Next steps

- Incremental dbt models partitioned by week once data grows
- Facility-level hour-of-day heatmap (when to schedule appointments)
- Swap the generator for a real ELD export (Samsara and Motive both have APIs)
- Airflow or Dagster to schedule the run nightly
