-- One row per planned stop: when the truck really got there and left, and
-- what detention is owed under that customer's contract terms.
with matched as (
    select * from {{ ref('int_stops_matched') }}
),

terms as (
    select * from {{ ref('detention_terms') }}
),

invoices as (
    select * from {{ ref('stg_invoices') }}
),

timed as (
    select
        m.*,
        t.free_minutes,
        t.rate_per_hour,
        t.billing_increment_minutes,
        t.late_arrival_voids_detention,
        extract(epoch from (m.departure_ts - m.arrival_ts))::numeric / 60.0 as dwell_minutes_raw,
        m.arrival_ts > m.appt_ts + interval '{{ var("late_grace_minutes") }} minutes' as arrived_late,
        -- Early arrivals don't start the clock before the appointment.
        extract(epoch from (m.departure_ts - greatest(m.arrival_ts, m.appt_ts)))::numeric / 60.0 as clock_minutes
    from matched as m
    left join terms as t using (customer_id)
),

billed as (
    select
        *,
        case
            when not is_matched then null
            when arrived_late and late_arrival_voids_detention then 0
            else (floor(greatest(clock_minutes - free_minutes, 0) / billing_increment_minutes)
                  * billing_increment_minutes)::numeric
        end as billable_minutes
    from timed
)

select
    b.stop_id,
    b.load_id,
    b.stop_type,
    b.customer_id,
    b.driver_id,
    b.facility_id,
    b.appt_ts::date                                          as appt_date,
    b.appt_ts,
    b.arrival_ts,
    b.departure_ts,
    b.is_matched,
    b.confidence,
    round(b.dwell_minutes_raw::numeric, 1)                   as dwell_minutes,
    b.arrived_late,
    round(extract(epoch from (b.arrival_ts - b.appt_ts))::numeric / 60.0, 1)
                                                             as minutes_vs_appt,
    b.free_minutes,
    b.rate_per_hour,
    b.billable_minutes,
    round(((b.billable_minutes / 60.0) * b.rate_per_hour)::numeric, 2) as detention_owed,
    coalesce(i.detention_billed, 0)                          as detention_billed,
    round(greatest((b.billable_minutes / 60.0) * b.rate_per_hour - coalesce(i.detention_billed, 0), 0)::numeric, 2)
                                                             as detention_unbilled
from billed as b
left join invoices as i
    on  i.load_id = b.load_id
    and i.stop_type = b.stop_type
