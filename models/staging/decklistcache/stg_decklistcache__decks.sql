-- One row per published deck with a resolved player_key (D24 step C).
-- player_key = display name, except when the same name has several decks in an event without
-- pairings (an MTGO League where one player went 5-0 more than once): then 'name #2', 'name #3'
-- in file order, so each run is its own deck instead of having its cards summed together.
-- Ambiguous names (stg_decklistcache__ambiguous_players) are excluded.
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

decks as (
    select
        tournament_id,
        unnest(cast(payload -> 'Decks' as json[]))                  as d,
        generate_subscripts(cast(payload -> 'Decks' as json[]), 1)  as deck_idx
    from latest
),

named as (
    select
        tournament_id,
        deck_idx,
        d ->> 'Player'                                                          as player_name,
        row_number() over (partition by tournament_id, d ->> 'Player' order by deck_idx) as deck_n,
        count(*) over (partition by tournament_id, d ->> 'Player')              as n_decks,
        d
    from decks
)

select
    n.tournament_id,
    n.deck_idx,
    case
        when n.n_decks = 1 or n.deck_n = 1 then n.player_name
        else n.player_name || ' #' || n.deck_n
    end                                                         as player_key,
    n.player_name,
    n.d ->> 'Result'                                            as result_label,
    coalesce(json_array_length(n.d, '$.Mainboard'), 0) > 0      as has_decklist,
    n.d -> 'Mainboard'                                          as mainboard,
    n.d -> 'Sideboard'                                          as sideboard
from named as n
left join {{ ref('stg_decklistcache__ambiguous_players') }} as a
  on a.tournament_id = n.tournament_id and a.player_name = n.player_name
where a.player_name is null
