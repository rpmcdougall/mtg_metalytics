-- One row per player per tournament: everyone in Standings plus anyone with a published deck
-- (League files have decks but no standings). Players are keyed by display name, which is
-- unique within an event in this source; pairings use the same names.
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

standings as (
    select tournament_id, unnest(cast(payload -> 'Standings' as json[])) as s
    from latest
),

decks as (
    select tournament_id, unnest(cast(payload -> 'Decks' as json[])) as d
    from latest
),

standing_rows as (
    select
        tournament_id,
        s ->> 'Player'                          as player_name,
        try_cast(s ->> 'Rank' as integer)       as standing,
        try_cast(s ->> 'Wins' as integer)       as wins,
        try_cast(s ->> 'Losses' as integer)     as losses,
        try_cast(s ->> 'Draws' as integer)      as draws
    from standings
),

deck_rows as (
    select
        tournament_id,
        d ->> 'Player'                                              as player_name,
        d ->> 'Result'                                              as result_label,
        coalesce(json_array_length(d, '$.Mainboard'), 0) > 0        as has_decklist
    from decks
)

select
    tournament_id,
    coalesce(s.player_name, d.player_name)          as player_key,
    cast(null as varchar)                           as player_id,
    coalesce(s.player_name, d.player_name)          as player_name,
    s.standing,
    s.wins,
    s.losses,
    s.draws,
    d.result_label,                                 -- '1st Place', '5-0', ...
    coalesce(d.has_decklist, false)                 as has_decklist
from standing_rows as s
full outer join deck_rows as d using (tournament_id, player_name)
