select
    facility_id,
    facility_name,
    facility_type,
    lat,
    lon,
    geofence_radius_m
from {{ ref('stg_facilities') }}
