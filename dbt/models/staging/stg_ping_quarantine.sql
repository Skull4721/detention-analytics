select driver_id, ts, lat, lon, speed_mph, reason
from {{ source('raw', 'ping_quarantine') }}
