select
    load_id,
    customer_id,
    driver_id,
    pickup_facility_id,
    pickup_appt,
    delivery_facility_id,
    delivery_appt,
    linehaul_rate
from {{ source('raw', 'loads') }}
