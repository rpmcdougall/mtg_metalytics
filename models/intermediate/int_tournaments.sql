-- All Modern tournaments, one row each, across sources (TopDeck API + MTGODecklistCache).
-- tournament_id is unique across sources: TopDeck TIDs vs cache paths ('melee.gg/...').
-- source:     ingest system, 'topdeck' | 'decklistcache' (same values as the other int_* unions)
-- site:       where the event was published: 'topdeck.gg', 'melee.gg', 'mtgo.com', ...
-- platform:   'paper' | 'mtgo'
-- event_type: 'paper' for paper events; MTGO 'league' | 'challenge' | 'preliminary' | ...
with unioned as (
    select
        'topdeck'           as source,
        'topdeck.gg'        as site,
        'paper'             as platform,
        'paper'             as event_type,
        tournament_id,
        tournament_name,
        start_at,
        start_week,
        player_count,
        ingested_at
    from {{ ref('stg_topdeck__tournaments') }}

    union all

    select
        'decklistcache'     as source,
        replace(source, '_limited_data', '') as site,
        platform,
        event_type,
        tournament_id,
        tournament_name,
        start_at,
        start_week,
        player_count,
        ingested_at
    from {{ ref('stg_decklistcache__tournaments') }}
)

select *
from unioned
{% if var('as_of', '') %}
-- D32: point-in-time rebuild, keeping tournaments that started on or before as_of
where start_at < date '{{ var('as_of', '') }}' + interval 1 day
{% endif %}
