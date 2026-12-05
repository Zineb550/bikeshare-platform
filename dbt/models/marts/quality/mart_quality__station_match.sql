{{ config(tags=['trips']) }}

-- How trip station numbers were linked to GBFS stations, by method.
--   share_of_stations  = trip station numbers matched this way / all trip station numbers
--   share_of_trip_ends = trip starts and ends at those stations / all trip starts and ends
-- median_distance_m checks the match: distance between the trips' median
-- position for the number and the GBFS station position.
select
    match_method,
    count(*) as trip_stations,
    sum(trip_ends) as trip_ends,
    count(*) / sum(count(*)) over () as share_of_stations,
    sum(trip_ends) / sum(sum(trip_ends)) over () as share_of_trip_ends,
    median(match_distance_m) as median_distance_m,
    max(match_distance_m) as max_distance_m
from {{ ref('int_trips__station_match') }}
group by match_method
