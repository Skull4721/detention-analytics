select
    driver_id,
    driver_name,
    hire_date,
    (current_date - hire_date) / 365.25 as years_of_service
from {{ ref('stg_drivers') }}
