-- One row per card per deck per board (main / side).
-- deckObj is assumed to look like:
--   {"Mainboard": {"Card Name": {"id": "<scryfall id>", "count": 4}, ...}, "Sideboard": {...}}
-- Shape confirmed 2026-12-01; deckObj also carries a `metadata` object, which is ignored.
-- A bare integer value ({"Card": 4}) is tolerated but hasn't been seen in real data.
-- In real data `decklist` is set exactly when deckObj is, so no text-only lists are skipped.
with boards as (
    select tournament_id, player_key, 'main' as board, deck_obj -> 'Mainboard' as cards
    from {{ ref('stg_topdeck__standings') }}
    where has_decklist
    union all
    select tournament_id, player_key, 'side' as board, deck_obj -> 'Sideboard' as cards
    from {{ ref('stg_topdeck__standings') }}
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
    -- normalised join key (macros/card_key.sql): lower-case front face of DFC / split cards
    {{ card_key('e.key') }}                                    as card_key,
    coalesce(try_cast(e.value ->> 'count' as integer),
             try_cast(cast(e.value as varchar) as integer))     as copies
from entries
where coalesce(try_cast(e.value ->> 'count' as integer),
               try_cast(cast(e.value as varchar) as integer), 0) > 0
