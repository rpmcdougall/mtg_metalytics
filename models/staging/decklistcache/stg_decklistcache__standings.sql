-- One row per player per tournament: everyone in Standings plus anyone with a published deck
-- (League files have decks but no standings). Players are keyed by display name, with two
-- exceptions (D24 step C): ambiguous names are dropped, and repeat League runs by one player get
-- 'name #2', ... (see stg_decklistcache__decks).
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

standings as (
    select tournament_id, unnest(cast(payload -> 'Standings' as json[])) as s
    from latest
),

standing_rows as (
    -- ambiguous names (two people, one display name) are dropped: their games can't be attributed
    select
        st.tournament_id,
        st.s ->> 'Player'                          as player_name,
        try_cast(st.s ->> 'Rank' as integer)       as standing,
        try_cast(st.s ->> 'Wins' as integer)       as wins,
        try_cast(st.s ->> 'Losses' as integer)     as losses,
        try_cast(st.s ->> 'Draws' as integer)      as draws
    from standings as st
    left join {{ ref('stg_decklistcache__ambiguous_players') }} as a
      on a.tournament_id = st.tournament_id and a.player_name = (st.s ->> 'Player')
    where a.player_name is null
),

deck_rows as (
    select tournament_id, player_key, player_name, result_label, has_decklist
    from {{ ref('stg_decklistcache__decks') }}
)

select
    coalesce(s.tournament_id, d.tournament_id)      as tournament_id,
    coalesce(d.player_key, s.player_name)           as player_key,
    cast(null as varchar)                           as player_id,
    coalesce(s.player_name, d.player_name)          as player_name,
    s.standing,
    s.wins,
    s.losses,
    s.draws,
    d.result_label,                                 -- '1st Place', '5-0', ...
    coalesce(d.has_decklist, false)                 as has_decklist
from standing_rows as s
-- a player's (only) deck has player_key = their name; repeat League runs ('name #2') have no
-- standings row and come through the outer join on their own
full outer join deck_rows as d
  on d.tournament_id = s.tournament_id and d.player_key = s.player_name
