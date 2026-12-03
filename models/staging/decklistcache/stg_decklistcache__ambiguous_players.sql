-- Display names whose games and decks can't be attributed to one person, per tournament (D24 step C).
-- The cache identifies players by display name only, so in a few paper events two people share a
-- name; joining by name then fans matches out (3,430 duplicate match rows over 12 months).
-- A name is ambiguous when it has two standings rows, or two published decks in an event that
-- has pairings. (Two decks in an event WITHOUT pairings is an MTGO League where the same player
-- went 5-0 twice: those decks get distinct keys in stg_decklistcache__decks instead.)
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

standing_names as (
    select tournament_id, s ->> 'Player' as player_name
    from (
        select tournament_id, unnest(cast(payload -> 'Standings' as json[])) as s
        from latest
    )
),

paired as (
    -- events with pairings (paper / Challenges); Leagues have none
    select tournament_id
    from latest
    where coalesce(json_array_length(payload, '$.Rounds'), 0) > 0
),

deck_names as (
    select tournament_id, d ->> 'Player' as player_name
    from (
        select tournament_id, unnest(cast(payload -> 'Decks' as json[])) as d
        from latest
        where tournament_id in (select tournament_id from paired)
    )
),

duplicated_standings as (
    select tournament_id, player_name, 'two standings rows' as reason
    from standing_names
    group by tournament_id, player_name
    having count(*) > 1
),

duplicated_decks as (
    select tournament_id, player_name, 'two decks in an event with pairings' as reason
    from deck_names
    group by tournament_id, player_name
    having count(*) > 1
)

select tournament_id, player_name, string_agg(reason, '; ') as reason
from (select * from duplicated_standings union all select * from duplicated_decks)
group by tournament_id, player_name
