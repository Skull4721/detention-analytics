select
    c.customer_id,
    c.customer_name,
    t.free_minutes,
    t.rate_per_hour,
    t.billing_increment_minutes,
    t.late_arrival_voids_detention
from {{ ref('stg_customers') }} as c
left join {{ ref('detention_terms') }} as t using (customer_id)
