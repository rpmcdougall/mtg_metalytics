-- Archetype share per platform over the last {{ var('window_days', 60) }} days, side by side (D17).
-- Grain: 1 row per (platform, archetype); platform in ('paper', 'mtgo', 'all').
-- Why: Melee/TopDeck publish (almost) every deck in an event, while MTGO publishes only the top 32
-- of each Challenge, so MTGO shares overweight winning archetypes. This mart makes that
-- difference visible; meta_share and sleeper_score use one field (field_platform, default paper).
-- MTGO Leagues are excluded unless include_leagues=1 (D15). Shares sum to 1 per platform.
with bounds as (
    select max(start_at) - to_days({{ var('window_days', 60) }}) as window_start
    from {{ ref('int_tournaments') }}
),

decks as (
    select platform, archetype
    from {{ ref('int_deck_archetypes') }}, bounds
    where start_at >= bounds.window_start
      and ({{ var('include_leagues', 0) }} = 1 or event_type <> 'league')
),

counts as (
    select platform, archetype, count(*) as decks
    from decks
    group by platform, archetype
    union all
    select 'all' as platform, archetype, count(*) as decks
    from decks
    group by archetype
)

select
    platform,
    archetype,
    decks,
    decks / sum(decks) over (partition by platform)     as share
from counts
order by platform, decks desc, archetype
