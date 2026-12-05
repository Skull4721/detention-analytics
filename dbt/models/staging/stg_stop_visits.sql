select
    visit_id,
    driver_id,
    facility_id,
    arrival_ts,
    departure_ts,
    round((extract(epoch from (departure_ts - arrival_ts)) / 60.0)::numeric, 1) as visit_minutes,
    ping_count,
    max_gap_minutes,
    confidence
from {{ source('raw', 'stop_visits') }}
