-- One row per (field scope, public deck) in the last history_window_days (365), with the deck's
-- weight in shares (D19). Scopes: the deck's own platform ('paper' / 'mtgo') and 'all'.
-- in_field_window marks the last field_window_days (60): the "current field" (D21). Weights are
-- computed per event and per week, so widening the history window doesn't change them.
--
-- Raw deck counts let one huge event or one busy week dominate a 60-day share (Oct 2026: one week
-- held ~70% of paper decks). Two caps fix that, applied per scope:
--   event_weight = least(1, field_event_cap / decks in the event)
--       -> an event counts for at most field_event_cap decks in total
--   weight       = event_weight * least(1, field_week_cap / sum(event_weight) in the week)
--       -> a week counts for at most field_week_cap effective decks; full weeks count equally,
--          thin weeks count by their actual size (so 5 decks can't swing the field)
-- MTGO Leagues are excluded unless include_leagues=1 (D15).
with bounds as (
    select
        max(start_at) - to_days({{ var('history_window_days', 365) }})  as history_start,
        max(start_at) - to_days({{ var('field_window_days', 60) }})     as field_start
    from {{ ref('int_tournaments') }}
),

decks as (
    select
        d.tournament_id, d.player_key, d.archetype, d.platform, d.start_at, d.start_week,
        d.has_banned_card,
        d.start_at >= bounds.field_start as in_field_window
    from {{ ref('int_deck_archetypes') }} as d, bounds
    where d.start_at >= bounds.history_start
      and ({{ var('include_leagues', 0) }} = 1 or d.event_type <> 'league')
),

scoped as (
    select *, platform as scope from decks
    union all
    select *, 'all' as scope from decks
),

event_weighted as (
    select
        *,
        least(
            1.0,
            {{ var('field_event_cap', 128) }}::double
                / count(*) over (partition by scope, tournament_id)
        ) as event_weight
    from scoped
)

select
    scope,
    tournament_id,
    player_key,
    archetype,
    platform,
    start_at,
    start_week,
    has_banned_card,
    in_field_window,
    event_weight,
    event_weight * least(
        1.0,
        {{ var('field_week_cap', 300) }}::double
            / sum(event_weight) over (partition by scope, start_week)
    ) as weight
from event_weighted
