-- Archetype share of public decklists, by tournament week.
-- Denominator = all public decks that week (including 'Unknown'), so shares sum to 1 per week.
-- Players without a public decklist are not counted at all. Only the field_platform field is counted
-- (D17, default paper); see meta_share_by_platform for the comparison.
with weekly as (
    select start_week, archetype, count(*) as decks
    from {{ ref('int_deck_archetypes') }}
    -- MTGO Leagues publish only 5-0 decks, which would inflate winning archetypes (D15)
    where ({{ var('include_leagues', 0) }} = 1 or event_type <> 'league')
      -- field_platform (D17): 'paper' (default; full fields), 'mtgo' (top-32 lists only) or 'all'
      and ('{{ var('field_platform', 'paper') }}' = 'all' or platform = '{{ var('field_platform', 'paper') }}')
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
