-- Pipeline SLA: fail the build if too many planned stops couldn't be matched to GPS.
select match_rate
from {{ ref('mart_data_quality') }}
where match_rate < {{ var('min_match_rate') }}
