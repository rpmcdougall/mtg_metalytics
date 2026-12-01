-- One row per tournament.
-- All TopDeck field names live in the staging layer; every guessed name is marked TODO(api)
-- so they can be fixed in one place once verified against https://topdeck.gg/openapi.json.
with latest as (
    -- raw is upserted per tournament, but guard against duplicates anyway
    select *
    from {{ source('raw', 'tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
)

select
    tournament_id,
    payload ->> 'tournamentName'                       as tournament_name,  -- TODO(api)
    coalesce(start_date, to_timestamp(cast(payload ->> 'startDate' as bigint))::timestamp)
                                                       as start_at,         -- TODO(api)
    cast(date_trunc('week', coalesce(start_date,
        to_timestamp(cast(payload ->> 'startDate' as bigint))::timestamp)) as date)
                                                       as start_week,
    try_cast(payload ->> 'swissNum' as integer)        as swiss_rounds,     -- TODO(api)
    try_cast(payload ->> 'topCut' as integer)          as top_cut,          -- TODO(api)
    json_array_length(payload, '$.standings')          as player_count,
    payload -> 'eventData' ->> 'city'                  as city,             -- TODO(api)
    payload -> 'eventData' ->> 'state'                 as state,            -- TODO(api)
    ingested_at
from latest
