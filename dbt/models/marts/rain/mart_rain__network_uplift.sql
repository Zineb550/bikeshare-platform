{{ config(tags=['trips', 'weather']) }}

-- Network-level answer: do arrivals rise in the hour before rain starts?
--   network_uplift = sum(actual_arrivals) / sum(expected_arrivals) over all onsets
-- Also split by weekday / weekend and the share of onsets with uplift above 1.
select
    'all' as day_type,
    count(*) as onsets,
    sum(actual_arrivals) as actual_arrivals,
    sum(expected_arrivals) as expected_arrivals,
    sum(actual_arrivals) / nullif(sum(expected_arrivals), 0) as network_uplift,
    avg(case when network_uplift > 1 then 1.0 else 0.0 end) as share_of_onsets_above_usual
from {{ ref('mart_rain__onset_events') }}
union all
select
    case when is_weekend then 'weekend' else 'weekday' end,
    count(*),
    sum(actual_arrivals),
    sum(expected_arrivals),
    sum(actual_arrivals) / nullif(sum(expected_arrivals), 0),
    avg(case when network_uplift > 1 then 1.0 else 0.0 end)
from {{ ref('mart_rain__onset_events') }}
group by is_weekend
