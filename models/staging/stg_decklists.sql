-- One row per card per deck per board (main / side).
-- deckObj is assumed to look like:
--   {"Mainboard": {"Card Name": {"id": "<scryfall id>", "count": 4}, ...}, "Sideboard": {...}}
-- TODO(api): verify deckObj shape. A bare integer value ({"Card": 4}) is also accepted.
-- TODO(api): when only a text `decklist` is provided (no deckObj) we currently skip the deck.
with boards as (
    select tournament_id, player_key, 'main' as board, deck_obj -> 'Mainboard' as cards
    from {{ ref('stg_standings') }}
    where has_decklist
    union all
    select tournament_id, player_key, 'side' as board, deck_obj -> 'Sideboard' as cards
    from {{ ref('stg_standings') }}
    where has_decklist and json_type(deck_obj, '$.Sideboard') = 'OBJECT'
),

entries as (
    select
        tournament_id,
        player_key,
        board,
        unnest(map_entries(cast(cards as map(varchar, json)))) as e
    from boards
)

select
    tournament_id,
    player_key,
    board,
    e.key                                                       as card_name,
    -- normalised join key: lower-case, front face only for DFC / split cards
    lower(trim(split_part(e.key, ' // ', 1)))                   as card_key,
    coalesce(try_cast(e.value ->> 'count' as integer),
             try_cast(cast(e.value as varchar) as integer))     as copies
from entries
where coalesce(try_cast(e.value ->> 'count' as integer),
               try_cast(cast(e.value as varchar) as integer), 0) > 0
