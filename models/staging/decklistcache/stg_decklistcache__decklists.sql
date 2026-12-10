-- One row per card per board per deck (keys from stg_decklistcache__decks). Cards are arrays of {"Count": 4, "CardName": "..."}.
-- card_key uses the same normalisation as TopDeck (macros/card_key.sql: lower-case front face).
with boards as (
    select tournament_id, player_key, 'main' as board,
           unnest(cast(mainboard as json[])) as c
    from {{ ref('stg_decklistcache__decks') }}
    where json_type(mainboard) = 'ARRAY'
    union all
    select tournament_id, player_key, 'side' as board,
           unnest(cast(sideboard as json[])) as c
    from {{ ref('stg_decklistcache__decks') }}
    where json_type(sideboard) = 'ARRAY'
)

select
    tournament_id,
    player_key,
    board,
    c ->> 'CardName'                                    as card_name,
    {{ card_key("c ->> 'CardName'") }}  as card_key,
    try_cast(c ->> 'Count' as integer)                  as copies
from boards
where try_cast(c ->> 'Count' as integer) > 0
