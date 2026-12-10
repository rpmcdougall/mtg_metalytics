-- One row per (archetype, opponent, sideboard card): does the archetype do better against that
-- opponent when the card is in its sideboard? (D26) CORRELATION, NOT CAUSE: lists that run a card
-- also differ in pilot, era and the rest of the 75; matches by one pilot aren't independent, so
-- the SE is optimistic. Use it to find candidates, not to prove them.
--
-- Matches: int_archetype_matches over the last {{ var('matchup_window_days', 180) }} days, from the
-- archetype's seat (each match once per direction, like matchup_matrix); no mirrors, no Unknown.
-- score = 1 / 0.5 / 0 for W / D / L.
-- win_rate_with / _without = mean score in matches where the deck did / didn't board the card
-- lift     = win_rate_with - win_rate_without
-- lift_se  = sqrt(Var_with + Var_without), Var = (mean(score^2) - mean(score)^2) / n per group
--            (same per-match variance as ev_top6_se, D18)
-- lift_lb / _ub = lift -/+ confidence_z * lift_se
-- Rows need >= {{ var('sideboard_min_matches', 20) }} matches both with and without the card.
with bounds as (
    select max(start_at) - to_days({{ var('matchup_window_days', 180) }}) as window_start
    from {{ ref('int_tournaments') }}
),

matches as (
    select
        m.tournament_id,
        m.player_key,
        m.archetype,
        m.opponent_archetype,
        case m.result when 'W' then 1.0 when 'D' then 0.5 else 0.0 end as score
    from {{ ref('int_archetype_matches') }} as m
    cross join bounds as b
    where m.start_at >= b.window_start
      and m.archetype <> m.opponent_archetype
      and m.archetype <> 'Unknown'
      and m.opponent_archetype <> 'Unknown'
),

side_cards as (
    select tournament_id, player_key, card_key, min(card_name) as card_name
    from {{ ref('int_decklists') }}
    where board = 'side' and copies > 0
    group by tournament_id, player_key, card_key
),

pair_totals as (
    select archetype, opponent_archetype,
           count(*) as n, sum(score) as s, sum(score * score) as s2
    from matches
    group by all
),

with_card as (
    select m.archetype, m.opponent_archetype, c.card_key, min(c.card_name) as card_name,
           count(*) as n, sum(m.score) as s, sum(m.score * m.score) as s2
    from matches as m
    join side_cards as c using (tournament_id, player_key)
    group by m.archetype, m.opponent_archetype, c.card_key
),

groups as (
    select
        w.archetype,
        w.opponent_archetype,
        w.card_key,
        w.card_name,
        w.n                 as n_with,
        w.s / w.n           as p_with,
        w.s2 / w.n          as q_with,
        t.n - w.n           as n_without,
        (t.s - w.s) / nullif(t.n - w.n, 0)      as p_without,
        (t.s2 - w.s2) / nullif(t.n - w.n, 0)    as q_without
    from with_card as w
    join pair_totals as t using (archetype, opponent_archetype)
    where w.n >= {{ var('sideboard_min_matches', 20) }}
      and t.n - w.n >= {{ var('sideboard_min_matches', 20) }}
),

lifted as (
    select
        *,
        p_with - p_without                                          as lift,
        sqrt(greatest((q_with - p_with * p_with) / n_with, 0)
             + greatest((q_without - p_without * p_without) / n_without, 0)) as lift_se
    from groups
)

select
    archetype,
    opponent_archetype,
    card_key,
    card_name,
    cast(n_with as bigint)                                  as matches_with,
    cast(n_without as bigint)                               as matches_without,
    p_with                                                  as win_rate_with,
    p_without                                               as win_rate_without,
    lift,
    lift_se,
    lift - {{ var('confidence_z', 1.96) }} * lift_se       as lift_lb,
    lift + {{ var('confidence_z', 1.96) }} * lift_se       as lift_ub
from lifted
