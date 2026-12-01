-- One row per player per tournament (final standings order).
-- player_key = TopDeck user id when present, else display name; the same key is built in
-- stg_matches so standings, decklists and pairings join cleanly.
with latest as (
    -- latest landed version per tournament (same rule as stg_tournaments)
    select *
    from {{ source('raw', 'tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

exploded as (
    select
        t.tournament_id,
        unnest(cast(t.payload -> 'standings' as json[]))                   as s,
        generate_subscripts(cast(t.payload -> 'standings' as json[]), 1)   as standing
    from latest as t
)

select
    tournament_id,
    coalesce(nullif(s ->> 'id', ''), s ->> 'name')        as player_key,
    s ->> 'id'                                             as player_id,     -- TODO(api)
    s ->> 'name'                                           as player_name,   -- TODO(api)
    standing,
    try_cast(s ->> 'wins' as integer)                      as wins,          -- TODO(api)
    try_cast(s ->> 'losses' as integer)                    as losses,        -- TODO(api)
    try_cast(s ->> 'draws' as integer)                     as draws,         -- TODO(api)
    s ->> 'decklist'                                       as decklist_raw,  -- TODO(api): URL or text
    s -> 'deckObj'                                         as deck_obj,      -- TODO(api)
    -- a deck counts as "public" when we got a structured mainboard
    coalesce(json_type(s, '$.deckObj.Mainboard') = 'OBJECT', false) as has_decklist
from exploded
