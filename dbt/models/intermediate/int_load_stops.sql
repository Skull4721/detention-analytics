-- Unpivot each load into its two stops (pickup, delivery).
with loads as (
    select * from {{ ref('stg_loads') }}
)

select
    load_id || '-P'          as stop_id,
    load_id,
    customer_id,
    driver_id,
    'pickup'                 as stop_type,
    pickup_facility_id       as facility_id,
    pickup_appt              as appt_ts
from loads

union all

select
    load_id || '-D',
    load_id,
    customer_id,
    driver_id,
    'delivery',
    delivery_facility_id,
    delivery_appt
from loads
