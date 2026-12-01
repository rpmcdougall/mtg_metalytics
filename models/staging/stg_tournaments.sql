-- One row per tournament.
-- All TopDeck field names live in the staging layer. Field names were confirmed against real
-- payloads on 2026-12-01 (metalytics inspect-raw) unless marked TODO(api).
with latest as (
    -- raw is upserted per tournament, but guard against duplicates anyway
    select *
    from {{ source('raw', 'tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
)

select
    tournament_id,
    payload ->> 'tournamentName'                       as tournament_name,
    coalesce(start_date, to_timestamp(cast(payload ->> 'startDate' as bigint))::timestamp)
                                                       as start_at,
    cast(date_trunc('week', coalesce(start_date,
        to_timestamp(cast(payload ->> 'startDate' as bigint))::timestamp)) as date)
                                                       as start_week,
    try_cast(payload ->> 'swissNum' as integer)        as swiss_rounds,
    try_cast(payload ->> 'topCut' as integer)          as top_cut,
    json_array_length(payload, '$.standings')          as player_count,
    payload -> 'eventData' ->> 'city'                  as city,             -- TODO(api): eventData keys unconfirmed
    payload -> 'eventData' ->> 'state'                 as state,            -- TODO(api): eventData keys unconfirmed
    ingested_at
from latest
