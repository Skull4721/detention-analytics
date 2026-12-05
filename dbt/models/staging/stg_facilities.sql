select
    facility_id,
    name as facility_name,
    facility_type,
    lat,
    lon,
    geofence_radius_m
from {{ source('raw', 'facilities') }}
