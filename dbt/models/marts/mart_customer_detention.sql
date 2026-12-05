-- How much of the detention each customer owes are we actually invoicing?
select
    c.customer_id,
    c.customer_name,
    c.free_minutes,
    c.rate_per_hour,
    count(*)                                                            as stops,
    count(*) filter (where s.billable_minutes > 0)                      as stops_with_detention,
    round(sum(s.billable_minutes) / 60.0, 1)                            as detention_hours,
    sum(s.detention_owed)                                               as detention_owed,
    sum(s.detention_billed)                                             as detention_billed,
    sum(s.detention_unbilled)                                           as detention_unbilled,
    round(100.0 * sum(s.detention_billed) / nullif(sum(s.detention_owed), 0), 1) as capture_rate_pct
from {{ ref('fct_stops') }} as s
inner join {{ ref('dim_customer') }} as c using (customer_id)
where s.is_matched
group by c.customer_id, c.customer_name, c.free_minutes, c.rate_per_hour
