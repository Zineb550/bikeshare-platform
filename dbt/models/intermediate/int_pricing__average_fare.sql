{{ config(tags=['live']) }}

-- Average price of one rental, used to value lost rentals.
--   e-bike fare  = unlock price + per-minute price x median e-bike trip minutes,
--                  prices from the GBFS EBIKE_SINGLE_RIDE plan (per-minute price
--                  parsed from its description, var ebike_per_minute_fallback_usd
--                  if absent);
--   classic fare = var classic_single_ride_fare_usd (the feed publishes no
--                  classic plan: this is an assumption, shown in the dashboard);
--   average fare = e-bike share of historical trips x e-bike fare
--                  + (1 - e-bike share) x classic fare.
-- Members pay a subscription, not per ride, so this is an upper bound.
with ebike_plan as (
    select unlock_price, per_minute_price
    from {{ ref('stg_gbfs__pricing_plans') }}
    where plan_id = 'EBIKE_SINGLE_RIDE'
),

history as (
    select
        count(*) filter (where rideable_type = 'electric_bike') / nullif(count(*), 0) as ebike_trip_share,
        median(duration_minutes) filter (where rideable_type = 'electric_bike') as median_ebike_minutes
    from {{ ref('fct_trips') }}
),

fares as (
    select
        p.unlock_price as ebike_unlock_usd,
        coalesce(p.per_minute_price, {{ var('ebike_per_minute_fallback_usd') }}) as ebike_per_minute_usd,
        p.per_minute_price is not null as per_minute_from_feed,
        h.ebike_trip_share,
        h.median_ebike_minutes,
        {{ var('classic_single_ride_fare_usd') }} as classic_fare_usd
    from history as h
    left join ebike_plan as p on true
)

select
    *,
    ebike_unlock_usd + ebike_per_minute_usd * median_ebike_minutes as ebike_fare_usd,
    ebike_trip_share * (ebike_unlock_usd + ebike_per_minute_usd * median_ebike_minutes)
        + (1 - ebike_trip_share) * classic_fare_usd as average_fare_usd,
    ebike_unlock_usd is not null as ebike_price_from_feed
from fares
