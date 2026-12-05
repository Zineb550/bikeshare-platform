{#
  Great-circle distance in metres between two lat/lon points (haversine,
  Earth radius 6 371 km). Accurate to well under 1% at city scale, which is
  all the station matching and rebalancing pairing need.
#}
{% macro haversine_m(lat1, lon1, lat2, lon2) -%}
    (2 * 6371000 * asin(sqrt(
        pow(sin(radians(({{ lat2 }}) - ({{ lat1 }})) / 2), 2)
        + cos(radians({{ lat1 }})) * cos(radians({{ lat2 }}))
          * pow(sin(radians(({{ lon2 }}) - ({{ lon1 }})) / 2), 2)
    )))
{%- endmacro %}
