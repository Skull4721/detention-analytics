with stops as (
    select * from {{ ref('fct_stops') }}
    where is_matched
),

weekly as (
    select
        d.week_start,
        count(*)                              as stops,
        round(avg(s.dwell_minutes), 1)        as avg_dwell_minutes,
        round(sum(s.billable_minutes) / 60.0, 1) as detention_hours,
        sum(s.detention_owed)                 as detention_owed,
        sum(s.detention_billed)               as detention_billed,
        sum(s.detention_unbilled)             as detention_unbilled
    from stops as s
    inner join {{ ref('dim_date') }} as d on d.date_day = s.appt_date
    group by d.week_start
)

select
    *,
    round(avg(detention_owed) over (
        order by week_start rows between 3 preceding and current row
    ), 2) as detention_owed_4wk_avg,
    round(100.0 * detention_billed / nullif(detention_owed, 0), 1) as capture_rate_pct
from weekly
