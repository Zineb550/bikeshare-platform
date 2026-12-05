{{ config(tags=['live']) }}

-- Latest known attributes of every GBFS station ever seen, in or out of New York
-- (out-of-scope stations are needed to recognise trips that start or end there).
select *
from {{ ref('stg_gbfs__station_information') }}
qualify row_number() over (partition by station_id order by info_updated_at_utc desc) = 1
