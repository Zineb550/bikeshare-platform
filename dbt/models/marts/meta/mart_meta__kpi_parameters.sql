{{ config(tags=['live']) }}

-- The thresholds and assumptions (dbt vars) behind the KPIs, published so the
-- dashboard can show the exact values next to the numbers they drive.
{% set parameters = [
    ('nyc_region_names', 'GBFS regions kept as New York City'),
    ('snapshot_max_interval_seconds', 'Longest time one snapshot can stand for; longer is a collection gap'),
    ('collection_gap_minutes', 'Gap between snapshots reported as a collection gap'),
    ('stale_last_reported_minutes', 'Station counted as stale after this many minutes without a report'),
    ('min_trip_seconds', 'Shorter trips are rejected'),
    ('max_trip_hours', 'Longer trips are rejected'),
    ('station_match_max_distance_m', 'Coordinate fallback distance for trip station matching'),
    ('rainy_hour_min_precip_mm', 'Precipitation at or above which an hour is rainy'),
    ('dry_hour_max_precip_mm', 'Precipitation at or below which an hour is dry'),
    ('rain_alert_horizon_hours', 'Forecast horizon searched for a rain onset'),
    ('rain_alert_min_fill_ratio', 'Minimum fill ratio for a station to appear in the rain alert'),
    ('rain_uplift_min_expected_arrivals', 'Below this, a station uses the network uplift'),
    ('donor_min_fill_ratio', 'Rebalancing donor: fill ratio at or above'),
    ('receiver_max_fill_ratio', 'Rebalancing receiver: fill ratio at or below'),
    ('rebalancing_target_fill_ratio', 'Fill ratio moves aim for'),
    ('rebalancing_max_distance_m', 'Maximum donor to receiver distance'),
    ('classic_single_ride_fare_usd', 'Classic bike fare (assumption: not in the GBFS pricing feed)'),
    ('weekday_peak_hours', 'Weekday peak hours for station profiles'),
    ('commuter_min_weekday_peak_share', 'Commuter: weekday peak share at or above'),
    ('commuter_max_casual_share', 'Commuter: casual share at or below'),
    ('leisure_min_weekend_share', 'Leisure: weekend share at or above'),
    ('leisure_min_casual_share', 'Leisure: or casual share at or above'),
    ('profile_min_departures', 'Stations with fewer departures are not profiled'),
] %}

{% for name, description in parameters %}
select '{{ name }}' as parameter, '{{ var(name) | string | replace("'", "") }}' as value, '{{ description }}' as description
{% if not loop.last %}union all{% endif %}
{% endfor %}
