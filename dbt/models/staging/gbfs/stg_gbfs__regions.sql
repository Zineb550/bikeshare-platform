-- Latest known name of each GBFS region.
select
    region_id,
    name as region_name,
    to_timestamp(feed_last_updated) at time zone 'UTC' as feed_updated_at_utc
from {{ source('raw', 'gbfs_system_regions') }}
qualify row_number() over (partition by region_id order by feed_last_updated desc, loaded_at desc) = 1
