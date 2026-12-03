-- Archetype share by calendar month over the last {{ var('history_window_days', 365) }} days (D21).
-- Grain: 1 row per (platform, month, archetype); platform in ('paper', 'mtgo', 'all').
-- share uses the same event- and week-capped weights as the field (int_deck_weights, D19), so a
-- giant event can't dominate its month. Shares sum to 1 per (platform, month).
-- is_reliable = the month has at least min_month_decks public decks on that platform; peaks
-- (used to spot decks that "faded") only count reliable months. History keeps archetypes that a
-- later ban killed: this is what was played, not the post-ban field.
with weighted as (
    select
        scope                                   as platform,
        cast(date_trunc('month', start_at) as date) as month,
        archetype,
        weight
    from {{ ref('int_deck_weights') }}
),

counts as (
    select platform, month, archetype, count(*) as decks, sum(weight) as weighted_decks
    from weighted
    group by all
)

select
    platform,
    month,
    archetype,
    decks,
    weighted_decks / sum(weighted_decks) over (partition by platform, month)   as share,
    sum(decks) over (partition by platform, month)                            as month_decks,
    sum(decks) over (partition by platform, month)
        >= {{ var('min_month_decks', 100) }}                                  as is_reliable
from counts
order by platform, month, share desc, archetype
