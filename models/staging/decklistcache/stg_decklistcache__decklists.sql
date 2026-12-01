-- One row per card per board per deck. Cards are arrays of {"Count": 4, "CardName": "..."}.
-- card_key uses the same normalisation as TopDeck (lower-case, front face of DFC / split cards).
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

decks as (
    select tournament_id, unnest(cast(payload -> 'Decks' as json[])) as d
    from latest
),

boards as (
    select tournament_id, d ->> 'Player' as player_key, 'main' as board,
           unnest(cast(d -> 'Mainboard' as json[])) as c
    from decks
    union all
    select tournament_id, d ->> 'Player' as player_key, 'side' as board,
           unnest(cast(d -> 'Sideboard' as json[])) as c
    from decks
    where json_type(d, '$.Sideboard') = 'ARRAY'
)

select
    tournament_id,
    player_key,
    board,
    c ->> 'CardName'                                    as card_name,
    lower(trim(split_part(c ->> 'CardName', ' // ', 1)))  as card_key,
    try_cast(c ->> 'Count' as integer)                  as copies
from boards
where try_cast(c ->> 'Count' as integer) > 0
