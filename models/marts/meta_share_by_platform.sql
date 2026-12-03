-- Archetype share per platform over the last {{ var('field_window_days', 60) }} days, side by side (D17).
-- Grain: 1 row per (platform, archetype); platform in ('paper', 'mtgo', 'all').
-- Why: Melee/TopDeck publish (almost) every deck in an event, while MTGO publishes only the top 32
-- of each Challenge, so MTGO shares overweight winning archetypes. This mart makes that
-- difference visible; meta_share and sleeper_score use one field (field_platform, default paper).
-- share            = weighted share: event and week caps from int_deck_weights (D19), the same
--                    definition sleeper_score uses
-- share_unweighted = plain deck-count share, for comparison
-- MTGO Leagues are excluded unless include_leagues=1 (D15). Shares sum to 1 per platform.
with counts as (
    select
        scope           as platform,
        archetype,
        count(*)        as decks,
        sum(weight)     as weighted_decks
    from {{ ref('int_deck_weights') }}
    where in_field_window
    group by scope, archetype
)

select
    platform,
    archetype,
    decks,
    weighted_decks / sum(weighted_decks) over (partition by platform)  as share,
    decks / sum(decks) over (partition by platform)                    as share_unweighted
from counts
order by platform, share desc, archetype
