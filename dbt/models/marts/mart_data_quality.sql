-- One-row health check of the pipeline, shown on the dashboard.
with stops as (
    select
        count(*)                                   as planned_stops,
        count(*) filter (where is_matched)         as matched_stops,
        count(*) filter (where confidence = 'low') as low_confidence_stops
    from {{ ref('fct_stops') }}
),

latest_run as (
    select * from {{ source('raw', 'etl_runs') }}
    order by run_at desc
    limit 1
)

select
    stops.planned_stops,
    stops.matched_stops,
    round(stops.matched_stops::numeric / nullif(stops.planned_stops, 0), 4) as match_rate,
    stops.low_confidence_stops,
    r.raw_pings,
    r.quarantined                                                         as quarantined_pings,
    round(r.quarantined::numeric / nullif(r.raw_pings, 0), 4)             as quarantine_rate,
    r.visits                                                              as detected_visits,
    r.run_at                                                              as etl_run_at
from stops
cross join latest_run as r
