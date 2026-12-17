-- One row per player per match (mirrored: every match appears twice), across sources.
-- depends_on: {{ ref('int_tournaments') }}
with unioned as (
    select
        'topdeck' as source, tournament_id, round_label, round_number, is_top_cut,
        player_key, player_name, opponent_key, opponent_name, result
    from {{ ref('stg_topdeck__matches') }}

    union all

    select
        'decklistcache' as source, tournament_id, round_label, round_number, is_top_cut,
        player_key, player_name, opponent_key, opponent_name, result
    from {{ ref('stg_decklistcache__matches') }}
)

select *
from unioned
{% if var('as_of', '') %}
-- D32: only tournaments on or before as_of (int_tournaments applies the cutoff)
where tournament_id in (select tournament_id from {{ ref('int_tournaments') }})
{% endif %}
