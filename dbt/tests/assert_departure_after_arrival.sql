select visit_id, arrival_ts, departure_ts
from {{ ref('stg_stop_visits') }}
where departure_ts <= arrival_ts
