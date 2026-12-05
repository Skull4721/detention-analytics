select driver_id, driver_name, hire_date
from {{ source('raw', 'drivers') }}
