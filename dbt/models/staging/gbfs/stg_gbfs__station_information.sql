{{ config(tags=['live']) }}

-- Station attributes per information snapshot, typed, with the New York scope
-- decided here once for every downstream model.
with regions as (
    select region_id, region_name from {{ ref('stg_gbfs__regions') }}
),

snapshots as (
    select
        station_id,
        short_name,
        trim(name) as station_name,
        lat as latitude,
        lon as longitude,
        capacity,
        region_id,
        station_type,
        to_timestamp(feed_last_updated) at time zone 'UTC' as info_updated_at_utc,
        loaded_at
    from {{ source('raw', 'gbfs_station_information') }}
    -- the same snapshot can be fetched twice (collector switch): keep one copy
    qualify row_number() over (partition by station_id, feed_last_updated order by loaded_at) = 1
)

select
    s.station_id,
    s.short_name,
    s.station_name,
    s.latitude,
    s.longitude,
    s.capacity,
    s.region_id,
    r.region_name,
    s.station_type,
    s.info_updated_at_utc,
    case
        when r.region_name is not null then r.region_name in {{ sql_list(var('nyc_region_names')) }}
        -- no usable region: decide from the short_name prefix used by Jersey City and Hoboken
        else not (
            {% for prefix in var('non_nyc_short_name_prefixes') %}
            upper(s.short_name) like '{{ prefix }}%'{% if not loop.last %} or {% endif %}
            {% endfor %}
        )
    end as is_nyc
from snapshots as s
left join regions as r on s.region_id = r.region_id
