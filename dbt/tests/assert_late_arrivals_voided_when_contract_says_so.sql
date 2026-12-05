-- Contract rule: if the customer's terms void detention on late arrival, we must not bill it.
select stop_id
from {{ ref('fct_stops') }}
where arrived_late
  and billable_minutes > 0
  and customer_id in (
      select customer_id from {{ ref('detention_terms') }} where late_arrival_voids_detention
  )
