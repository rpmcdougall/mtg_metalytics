-- One row per player per match (mirrored: every match appears twice), across sources.
select
    'topdeck' as source, tournament_id, round_label, round_number, is_top_cut,
    player_key, player_name, opponent_key, opponent_name, result
from {{ ref('stg_topdeck__matches') }}

union all

select
    'decklistcache' as source, tournament_id, round_label, round_number, is_top_cut,
    player_key, player_name, opponent_key, opponent_name, result
from {{ ref('stg_decklistcache__matches') }}
