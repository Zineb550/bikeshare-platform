{{ config(tags=['live']) }}

-- Latest version of each pricing plan. The feed only gives the unlock price as
-- a number; the per-minute rate is published in the description text
-- ("$4.99 unlock fee, $0.41 per minute.") and is parsed from it.
select
    plan_id,
    name as plan_name,
    currency,
    try_cast(price as double) as unlock_price,
    try_cast(regexp_extract(description, '\$([0-9]+(\.[0-9]+)?) per minute', 1) as double) as per_minute_price,
    description,
    to_timestamp(feed_last_updated) at time zone 'UTC' as feed_updated_at_utc
from {{ source('raw', 'gbfs_system_pricing_plans') }}
qualify row_number() over (partition by plan_id order by feed_last_updated desc, loaded_at desc) = 1
