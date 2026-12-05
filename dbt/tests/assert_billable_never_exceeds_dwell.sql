-- Detention can't be longer than the truck was actually there.
select stop_id, dwell_minutes, billable_minutes
from {{ ref('fct_stops') }}
where is_matched
  and billable_minutes > dwell_minutes
