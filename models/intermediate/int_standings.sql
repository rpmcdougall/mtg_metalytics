-- One row per player per tournament, across sources. player_key is unique within a tournament.
select
    'topdeck' as source, tournament_id, player_key, player_name, standing, wins, losses, draws,
    has_decklist
from {{ ref('stg_topdeck__standings') }}

union all

select
    'decklistcache' as source, tournament_id, player_key, player_name, standing, wins, losses,
    draws, has_decklist
from {{ ref('stg_decklistcache__standings') }}
