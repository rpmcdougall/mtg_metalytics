-- One row per player per tournament, across sources. player_key is unique within a tournament.
-- depends_on: {{ ref('int_tournaments') }}
with unioned as (
    select
        'topdeck' as source, tournament_id, player_key, player_name, standing, wins, losses, draws,
        has_decklist
    from {{ ref('stg_topdeck__standings') }}

    union all

    select
        'decklistcache' as source, tournament_id, player_key, player_name, standing, wins, losses,
        draws, has_decklist
    from {{ ref('stg_decklistcache__standings') }}
)

select *
from unioned
{% if var('as_of', '') %}
-- D32: only tournaments on or before as_of (int_tournaments applies the cutoff)
where tournament_id in (select tournament_id from {{ ref('int_tournaments') }})
{% endif %}
