{{ config(tags=['trips']) }}

-- Every New York local hour of the trip history, from the first to the last day
-- with trips. Used so that hours without any trip count as zero in averages.
with bounds as (
    select cast(min(started_at_ny) as date) as first_day, cast(max(started_at_ny) as date) as last_day
    from {{ ref('int_trips__validated') }}
    where reject_reason is null
)

select
    hour_start_ny,
    cast(hour_start_ny as date) as date_ny,
    isodow(hour_start_ny) as iso_weekday,
    hour(hour_start_ny) as hour_of_day,
    isodow(hour_start_ny) >= 6 as is_weekend
from bounds,
     generate_series(
         cast(first_day as timestamp),
         cast(last_day as timestamp) + interval 23 hour,
         interval 1 hour
     ) as g(hour_start_ny)
