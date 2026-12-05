-- Pipeline SLA: fail the build if an unusual share of raw pings was rejected
-- in the latest ETL run (usually means an upstream ELD export changed format).
with latest as (
    select * from {{ source('raw', 'etl_runs') }}
    order by run_at desc
    limit 1
)

select raw_pings, quarantined, quarantined::numeric / nullif(raw_pings, 0) as quarantine_rate
from latest
where quarantined::numeric / nullif(raw_pings, 0) > {{ var('max_quarantine_rate') }}
