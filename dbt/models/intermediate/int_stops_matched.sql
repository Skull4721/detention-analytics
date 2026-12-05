-- Match every planned stop to the GPS-detected visit by the same driver at the
-- same facility that started closest to the appointment time.
with stops as (
    select * from {{ ref('int_load_stops') }}
),

visits as (
    select * from {{ ref('stg_stop_visits') }}
),

candidates as (
    select
        s.stop_id,
        v.visit_id,
        v.arrival_ts,
        v.departure_ts,
        v.confidence,
        row_number() over (
            partition by s.stop_id
            order by abs(extract(epoch from (v.arrival_ts - s.appt_ts))), v.visit_id
        ) as closeness_rank
    from stops as s
    inner join visits as v
        on  v.driver_id = s.driver_id
        and v.facility_id = s.facility_id
        and v.arrival_ts between s.appt_ts - interval '{{ var("match_window_hours") }} hours'
                             and s.appt_ts + interval '{{ var("match_window_hours") }} hours'
)

select
    s.*,
    c.visit_id,
    c.arrival_ts,
    c.departure_ts,
    c.confidence,
    c.visit_id is not null as is_matched
from stops as s
left join candidates as c
    on c.stop_id = s.stop_id
   and c.closeness_rank = 1
