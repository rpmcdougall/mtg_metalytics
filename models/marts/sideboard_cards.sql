-- One row per (archetype, sideboard card): what that archetype's players board (D26).
-- Window: the last {{ var('sideboard_window_days', 90) }} days, anchored on the latest tournament.
-- Every public deck counts once (all platforms, MTGO Leagues included; sideboard choices don't
-- depend on where you play). archetype = 'All decks' gives field-wide rates, Unknown included;
-- Unknown gets no rows of its own.
--
-- play_rate        = decks with >= 1 copy in the sideboard / the archetype's decks in the window
-- avg_copies       = mean sideboard copies among the decks that run it
-- play_rate_recent = play_rate over the last {{ var('sideboard_recent_days', 28) }} days;
-- play_rate_prior  = over the rest of the window (NULL when that part has no decks)
-- Cards need >= {{ var('sideboard_min_decks', 5) }} decks to be listed (noise floor).
with bounds as (
    select
        max(start_at) - to_days({{ var('sideboard_window_days', 90) }})  as window_start,
        max(start_at) - to_days({{ var('sideboard_recent_days', 28) }})  as recent_start
    from {{ ref('int_tournaments') }}
),

decks as (
    select d.tournament_id, d.player_key, d.archetype, d.start_at >= b.recent_start as is_recent
    from {{ ref('int_deck_archetypes') }} as d
    cross join bounds as b
    where d.start_at >= b.window_start
),

deck_scopes as (
    -- each deck counts for its own archetype and for 'All decks'
    select tournament_id, player_key, archetype, is_recent from decks where archetype <> 'Unknown'
    union all
    select tournament_id, player_key, 'All decks', is_recent from decks
),

-- one row per deck and card: a DFC or a card listed twice in a file is summed, not duplicated
side_cards as (
    select tournament_id, player_key, card_key, min(card_name) as card_name, sum(copies) as copies
    from {{ ref('int_decklists') }}
    where board = 'side' and copies > 0
    group by tournament_id, player_key, card_key
),

denominators as (
    select
        archetype,
        count(*)                            as decks,
        count(*) filter (where is_recent)   as decks_recent,
        count(*) filter (where not is_recent) as decks_prior
    from deck_scopes
    group by archetype
),

counts as (
    select
        s.archetype,
        c.card_key,
        min(c.card_name)                                as card_name,
        count(*)                                        as decks_with_card,
        count(*) filter (where s.is_recent)             as decks_with_card_recent,
        count(*) filter (where not s.is_recent)         as decks_with_card_prior,
        avg(c.copies)                                   as avg_copies
    from deck_scopes as s
    join side_cards as c using (tournament_id, player_key)
    group by s.archetype, c.card_key
)

select
    c.archetype,
    c.card_key,
    c.card_name,
    cast(d.decks as bigint)                                         as decks,
    cast(c.decks_with_card as bigint)                               as decks_with_card,
    c.decks_with_card / d.decks                                     as play_rate,
    c.avg_copies,
    c.decks_with_card_recent / nullif(d.decks_recent, 0)            as play_rate_recent,
    c.decks_with_card_prior / nullif(d.decks_prior, 0)              as play_rate_prior,
    c.decks_with_card_recent / nullif(d.decks_recent, 0)
        - c.decks_with_card_prior / nullif(d.decks_prior, 0)        as play_rate_change
from counts as c
join denominators as d using (archetype)
where c.decks_with_card >= {{ var('sideboard_min_decks', 5) }}
