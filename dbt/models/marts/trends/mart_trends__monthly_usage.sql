{{ config(tags=['trips']) }}

-- Usage per calendar month of trip start (New York time):
--   mom_change = trips / previous month's trips - 1
--   ebike_share = electric_bike trips / trips; member_share = member trips / trips
select
    start_month as month,
    count(*) as trips,
    count(*) / lag(count(*)) over (order by start_month) - 1 as mom_change,
    count(*) filter (where rideable_type = 'electric_bike') / count(*) as ebike_share,
    count(*) filter (where member_casual = 'member') / count(*) as member_share,
    count(*) filter (where member_casual = 'casual') / count(*) as casual_share,
    avg(duration_minutes) as avg_duration_minutes,
    median(duration_minutes) as median_duration_minutes
from {{ ref('fct_trips') }}
group by start_month
