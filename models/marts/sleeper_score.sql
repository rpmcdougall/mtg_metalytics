-- Sleeper finder: how well does each archetype do against the field it would actually face?
--
-- Field   = public decks in the last {{ var('window_days', 60) }} days (same window as
--           matchup_matrix) on platform field_platform (default 'paper', D17). Matchups are
--           pooled across platforms. share_b = decks_b / all decks, 'Unknown' included as its own slice.
-- wr(a,b) = matchup_matrix.win_rate when the pair has >= min_matches matches, else 0.5.
--           Mirrors and anything involving 'Unknown' are 0.5 by definition.
--
-- ev_field        = Σ_b share_b · wr(a,b)                              (expected win rate vs field)
-- ev_top6         = Σ_{b in top N} share_b · wr(a,b) / Σ_{b in top N} share_b
--                   top N = the N most-played non-Unknown archetypes (var top_n, default 6)
-- coverage        = share of the (non-mirror) field where wr came from real data (>= min_matches)
-- coverage_top6   = same, restricted to the top-N field
-- projected_share = share after R rounds of discrete replicator dynamics (var replicator_rounds):
--                   share_{t+1}(a) = share_t(a) · EV_t(a) / Σ_x share_t(x) · EV_t(x)
--                   with EV_t recomputed against the evolving field each round.
-- sleeper_score   = ev_top6 - 0.5 (edge vs the top decks; thin samples already shrink to 0)
-- is_sleeper      = outside the top N, ev_top6 >= sleeper_min_ev, coverage_top6 >= sleeper_min_coverage
with recursive params as (
    select
        {{ var('min_matches', 10) }}::integer          as min_matches,
        {{ var('top_n', 6) }}::integer                 as top_n,
        {{ var('replicator_rounds', 3) }}::integer     as replicator_rounds,
        {{ var('sleeper_min_ev', 0.52) }}::double      as sleeper_min_ev,
        {{ var('sleeper_min_coverage', 0.5) }}::double as sleeper_min_coverage
),

bounds as (
    select max(start_at) - to_days({{ var('window_days', 60) }}) as window_start
    from {{ ref('int_tournaments') }}
),

field as (
    select archetype, count(*) as decks
    from {{ ref('int_deck_archetypes') }}, bounds
    where start_at >= bounds.window_start
      -- MTGO Leagues publish only 5-0 decks; excluded from the field by default (D15)
      and ({{ var('include_leagues', 0) }} = 1 or event_type <> 'league')
      -- the field you face: paper by default, since MTGO only publishes top-32 lists (D17)
      and ('{{ var('field_platform', 'paper') }}' = 'all' or platform = '{{ var('field_platform', 'paper') }}')
    group by all
),

ranked as (
    select
        archetype,
        decks,
        decks / sum(decks) over () as share,
        archetype <> 'Unknown'
            and row_number() over (
                partition by archetype = 'Unknown' order by decks desc, archetype
            ) <= (select top_n from params) as is_top_n
    from field
),

pairs as (
    -- every (archetype, opponent) combination with the win rate we will use
    select
        a.archetype,
        b.archetype                                 as opponent,
        b.share                                     as opp_share,
        b.is_top_n                                  as opp_is_top_n,
        a.archetype = b.archetype                   as is_mirror,
        coalesce(mm.matches, 0)                     as matches,
        coalesce(mm.matches, 0) >= p.min_matches    as is_observed,
        case when coalesce(mm.matches, 0) >= p.min_matches then mm.win_rate else 0.5 end as wr
    from ranked as a
    cross join ranked as b
    cross join params as p
    left join {{ ref('matchup_matrix') }} as mm
      on mm.archetype = a.archetype
     and mm.opponent_archetype = b.archetype
),

ev as (
    select
        archetype,
        sum(opp_share * wr)                                              as ev_field,
        sum(opp_share * wr) filter (where opp_is_top_n)
            / nullif(sum(opp_share) filter (where opp_is_top_n), 0)      as ev_top6,
        coalesce(sum(opp_share) filter (where is_observed), 0)
            / nullif(sum(opp_share) filter (where not is_mirror), 0)     as coverage,
        coalesce(sum(opp_share) filter (where is_observed and opp_is_top_n), 0)
            / nullif(sum(opp_share) filter (where opp_is_top_n and not is_mirror), 0)
                                                                         as coverage_top6,
        cast(sum(matches) filter (where not is_mirror) as bigint)        as matches_observed
    from pairs
    group by archetype
),

replicator(step, archetype, share) as (
    -- recursive CTE: step 0 is today's field, each step re-weights by EV vs the current field
    select 0, archetype, share::double from ranked
    union all
    select step + 1, archetype, share * ev_t / sum(share * ev_t) over ()
    from (
        select cur.step, cur.archetype, cur.share, sum(opp.share * p.wr) as ev_t
        from replicator as cur
        join pairs as p on p.archetype = cur.archetype
        join replicator as opp on opp.archetype = p.opponent and opp.step = cur.step
        where cur.step < (select replicator_rounds from params)
        group by all
    )
),

projected as (
    select archetype, share as projected_share
    from replicator
    where step = (select replicator_rounds from params)
)

select
    r.archetype,
    r.decks,
    r.share,
    e.ev_field,
    e.ev_top6,
    pr.projected_share,
    pr.projected_share - r.share                         as share_delta,
    e.coverage,
    e.coverage_top6,
    e.matches_observed,
    r.is_top_n,
    e.ev_top6 - 0.5                                      as sleeper_score,
    not r.is_top_n
        and r.archetype <> 'Unknown'
        and e.ev_top6 >= p.sleeper_min_ev
        and coalesce(e.coverage_top6, 0) >= p.sleeper_min_coverage as is_sleeper,
    '{{ var('field_platform', 'paper') }}'               as field_platform  -- which field (D17)
from ranked as r
join ev as e using (archetype)
join projected as pr using (archetype)
cross join params as p
order by is_sleeper desc, sleeper_score desc, r.share desc
