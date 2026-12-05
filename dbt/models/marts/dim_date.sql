-- Calendar spanning every appointment in the data.
with bounds as (
    select
        min(appt_ts)::date as first_day,
        max(appt_ts)::date as last_day
    from {{ ref('int_load_stops') }}
)

select
    d::date                              as date_day,
    extract(isodow from d)::int          as iso_day_of_week,
    to_char(d, 'Dy')                     as day_name,
    extract(isodow from d) in (6, 7)     as is_weekend,
    date_trunc('week', d)::date          as week_start,
    date_trunc('month', d)::date         as month_start
from bounds, generate_series(bounds.first_day::timestamp, bounds.last_day::timestamp, interval '1 day') as d
