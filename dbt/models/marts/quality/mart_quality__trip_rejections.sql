{{ config(tags=['trips']) }}

-- Trip rows kept and rejected, by reason (see int_trips__validated), plus CSV
-- lines the parser could not read at all (raw.trip_loads.parse_rejected_rows).
with validated as (
    select coalesce(reject_reason, 'valid') as outcome, count(*) as trip_rows
    from {{ ref('int_trips__validated') }}
    group by all
),

unparseable as (
    select 'csv_parse_error' as outcome, coalesce(sum(parse_rejected_rows), 0) as trip_rows
    from {{ source('raw', 'trip_loads') }}
),

combined as (
    select * from validated
    union all
    select * from unparseable
)

select
    outcome,
    trip_rows,
    trip_rows / sum(trip_rows) over () as share_of_rows
from combined
