-- One row per card per board per deck, across sources.
-- depends_on: {{ ref('int_tournaments') }}
with unioned as (
    select 'topdeck' as source, tournament_id, player_key, board, card_name, card_key, copies
    from {{ ref('stg_topdeck__decklists') }}

    union all

    select 'decklistcache' as source, tournament_id, player_key, board, card_name, card_key, copies
    from {{ ref('stg_decklistcache__decklists') }}
)

select *
from unioned
{% if var('as_of', '') %}
-- D32: only tournaments on or before as_of (int_tournaments applies the cutoff)
where tournament_id in (select tournament_id from {{ ref('int_tournaments') }})
{% endif %}
