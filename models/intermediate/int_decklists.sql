-- One row per card per board per deck, across sources.
select 'topdeck' as source, tournament_id, player_key, board, card_name, card_key, copies
from {{ ref('stg_topdeck__decklists') }}

union all

select 'decklistcache' as source, tournament_id, player_key, board, card_name, card_key, copies
from {{ ref('stg_decklistcache__decklists') }}
