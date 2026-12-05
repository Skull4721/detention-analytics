-- Which docks cost the fleet the most time and money?
with stops as (
    select * from {{ ref('fct_stops') }}
    where is_matched
),

by_facility as (
    select
        facility_id,
        count(*)                                                                   as stops,
        round(avg(dwell_minutes), 1)                                               as avg_dwell_minutes,
        round((percentile_cont(0.5) within group (order by dwell_minutes::float8))::numeric, 1)
                                                                                   as median_dwell_minutes,
        round((percentile_cont(0.9) within group (order by dwell_minutes::float8))::numeric, 1)
                                                                                   as p90_dwell_minutes,
        round(100.0 * avg(case when billable_minutes > 0 then 1 else 0 end), 1)    as pct_stops_with_detention,
        round(100.0 * avg(case when arrived_late then 1 else 0 end), 1)            as pct_late_arrivals,
        round(sum(billable_minutes) / 60.0, 1)                                     as detention_hours,
        sum(detention_owed)                                                        as detention_owed,
        sum(detention_billed)                                                      as detention_billed,
        sum(detention_unbilled)                                                    as detention_unbilled
    from stops
    group by facility_id
)

select
    f.facility_name,
    f.facility_type,
    b.*,
    dense_rank() over (order by b.detention_hours desc)                            as detention_rank,
    round(100.0 * b.detention_hours / nullif(sum(b.detention_hours) over (), 0), 1) as pct_of_fleet_detention,
    -- Pareto view: running share of all detention, worst facility first.
    round(
        100.0 * sum(b.detention_hours) over (
            order by b.detention_hours desc, b.facility_id
            rows between unbounded preceding and current row
        ) / nullif(sum(b.detention_hours) over (), 0),
        1
    )                                                                              as cumulative_pct_of_detention
from by_facility as b
inner join {{ ref('dim_facility') }} as f using (facility_id)
