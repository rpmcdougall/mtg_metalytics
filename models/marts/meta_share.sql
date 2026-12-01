-- Archetype share of public decklists, by tournament week.
-- Denominator = all public decks that week (including 'Unknown'), so shares sum to 1 per week.
-- Players without a public decklist are not counted at all. Sources are pooled (D15).
with weekly as (
    select start_week, archetype, count(*) as decks
    from {{ ref('int_deck_archetypes') }}
    -- MTGO Leagues publish only 5-0 decks, which would inflate winning archetypes (D15)
    where {{ var('include_leagues', 0) }} = 1 or event_type <> 'league'
    group by all
)

select
    start_week,
    archetype,
    decks,
    sum(decks) over (partition by start_week)            as total_decks,
    decks / sum(decks) over (partition by start_week)    as share
from weekly
order by start_week, decks desc, archetype
