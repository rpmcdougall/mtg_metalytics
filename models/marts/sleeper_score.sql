-- Sleeper finder: how well does each archetype do against the field it would actually face?
--
-- Field   = public decks in the last {{ var('field_window_days', 60) }} days (matchups use their own,
--           longer matchup_window_days, D20) on platform field_platform (default 'paper', D17). Matchups are
--           pooled across platforms.
-- share   = weighted share (int_deck_weights, D19): each event counts for at most
--           field_event_cap decks and each week for at most field_week_cap, so one huge event or
--           busy week can't dominate. share_unweighted = plain deck-count share, for comparison. share_b = decks_b / all decks, 'Unknown' included as its own slice.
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
-- ev_top6_se      = standard error of ev_top6 (D18). Shares are treated as fixed (thousands of decks);
--                   each observed matchup contributes w_b^2 * Var(p_hat), where w_b is the opponent's
--                   renormalised top-N share and, with match scores 1 / 0.5 / 0:
--                   Var(p_hat) = ((W + D/4)/n - p_hat^2) / n.
--                   Mirrors (exactly 0.5) and fallback pairs (< min_matches, assumed 0.5) add no
--                   variance: the fallback is an assumption, flagged by coverage_top6, not an estimate.
-- ev_top6_lb / _ub = ev_top6 -/+ confidence_z * ev_top6_se (default z = 1.96, ~95%)
-- ev_proj_top6    = the same EV, against the top N of the PROJECTED meta (after replicator_rounds),
--                   with its own band: "how does it do if the meta moves the way the numbers say"
-- share_recent / share_prior = weighted share in the last rising_recent_days vs the rest of the
--                   field window; share_growth = recent / prior
-- peak_share / peak_month   = highest reliable monthly share in the last 12 months
--                   (meta_share_monthly, D21)
-- sleeper_label (D21; the owner's target is lower-tier decks, not the A/B tiers):
--   positioned = outside the top N, coverage_top6 >= sleeper_min_coverage, and against the current
--                OR projected top N: EV >= sleeper_min_ev and lower bound > sleeper_min_lb
--   'faded & positioned'  positioned, peak_share >= faded_peak_min, share < faded_now_max
--   'rising'              positioned, share < rising_max_share, share_growth >= rising_min_growth
--   'rare & strong'       positioned, share < rare_max_share
--   (first match wins, in that order). is_sleeper = sleeper_label is not null.
with recursive params as (
    select
        {{ var('min_matches', 10) }}::integer          as min_matches,
        {{ var('top_n', 6) }}::integer                 as top_n,
        {{ var('replicator_rounds', 3) }}::integer     as replicator_rounds,
        {{ var('sleeper_min_ev', 0.52) }}::double      as sleeper_min_ev,
        {{ var('sleeper_min_coverage', 0.5) }}::double as sleeper_min_coverage,
        {{ var('sleeper_min_lb', 0.5) }}::double       as sleeper_min_lb,
        {{ var('confidence_z', 1.96) }}::double        as confidence_z,
        {{ var('rare_max_share', 0.03) }}::double      as rare_max_share,
        {{ var('faded_peak_min', 0.05) }}::double      as faded_peak_min,
        {{ var('faded_now_max', 0.02) }}::double       as faded_now_max,
        {{ var('rising_max_share', 0.05) }}::double    as rising_max_share,
        {{ var('rising_min_growth', 1.5) }}::double    as rising_min_growth,
        -- shrinkage strength actually used by matchup_matrix (D22); 0 = off
        coalesce(
            (select any_value(prior_k) from {{ ref('matchup_matrix') }}),
            case
                when {{ var('shrinkage_k', -1) }} >= 0 then {{ var('shrinkage_k', -1) }}::double
                else {{ var('shrinkage_k_fallback', 40) }}::double
            end
        )                                              as prior_k
),

recency as (
    select max(start_at) - to_days({{ var('rising_recent_days', 28) }}) as recent_start
    from {{ ref('int_tournaments') }}
),

history as (
    -- peak monthly share on the same platform, reliable months only (D21)
    select archetype, max(share) as peak_share, arg_max(month, share) as peak_month
    from {{ ref('meta_share_monthly') }}
    where platform = '{{ var('field_platform', 'paper') }}'
      and is_reliable
    group by archetype
),

field as (
    -- decks in the window on the chosen field (field_platform, default paper; D17), weighted so
    -- no single event or week dominates (int_deck_weights, D19). `decks` stays the raw count.
    -- Post-ban field (D20, default on): archetypes made illegal by seeds/banlist.csv are dropped,
    -- so their share is spread over the rest. Matchups against them are then never used either.
    select
        w.archetype,
        count(*)                                as decks,
        sum(w.weight)                           as weighted_decks,
        coalesce(sum(w.weight) filter (where w.start_at >= rc.recent_start), 0) as weighted_recent,
        coalesce(sum(w.weight) filter (where w.start_at < rc.recent_start), 0)  as weighted_prior,
        avg(w.has_banned_card::int)             as banned_card_pct
    from {{ ref('int_deck_weights') }} as w
    cross join recency as rc
    left join {{ ref('int_archetype_status') }} as s using (archetype)
    where w.scope = '{{ var('field_platform', 'paper') }}'
      and w.in_field_window
      and ({{ var('post_ban_field', 1) }} = 0 or not coalesce(s.is_dead, false))
    group by w.archetype
),

ranked as (
    select
        archetype,
        decks,
        weighted_decks / sum(weighted_decks) over () as share,
        decks / sum(decks) over ()                   as share_unweighted,
        weighted_recent / nullif(sum(weighted_recent) over (), 0) as share_recent,
        weighted_prior / nullif(sum(weighted_prior) over (), 0)   as share_prior,
        banned_card_pct,
        archetype <> 'Unknown'
            and row_number() over (
                partition by archetype = 'Unknown' order by weighted_decks desc, archetype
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
        -- win rate used for EV. With shrinkage (D22, prior_k > 0) every pair uses its shrunk rate,
        -- and a pair with no games at all is the prior: 50% with variance 1 / (4 (k + 1)).
        -- Without it (prior_k = 0): raw rate if >= min_matches, else 0.5 (D07).
        -- Mirrors are exactly 0.5 either way.
        case
            when a.archetype = b.archetype then 0.5
            when 'Unknown' in (a.archetype, b.archetype) then 0.5   -- by definition (D07)
            when p.prior_k > 0 then coalesce(mm.win_rate_shrunk, 0.5)
            when coalesce(mm.matches, 0) >= p.min_matches then mm.win_rate
            else 0.5
        end                                         as wr,
        case
            when a.archetype = b.archetype then 0
            when 'Unknown' in (a.archetype, b.archetype) then 0
            when p.prior_k > 0 then coalesce(mm.win_rate_shrunk_var, 1 / (4 * (p.prior_k + 1)))
            when coalesce(mm.matches, 0) >= p.min_matches
                then greatest(
                    (mm.wins + 0.25 * mm.draws) / mm.matches - mm.win_rate * mm.win_rate, 0
                ) / mm.matches
            else 0
        end                                         as wr_var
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
        -- Var(sum w_b p_b) = sum w_b^2 Var(p_b), with w_b = share_b / sum(top-N shares)
        sqrt(
            sum(opp_share * opp_share * wr_var) filter (where opp_is_top_n)
            / nullif(sum(opp_share) filter (where opp_is_top_n), 0) ^ 2
        )                                                                as ev_top6_se,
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
    select
        archetype,
        share as projected_share,
        archetype <> 'Unknown'
            and row_number() over (
                partition by archetype = 'Unknown' order by share desc, archetype
            ) <= (select top_n from params) as is_proj_top_n
    from replicator
    where step = (select replicator_rounds from params)
),

ev_proj as (
    -- same EV and SE as ev_top6, but weighted by the projected top N's projected shares
    select
        p.archetype,
        sum(o.projected_share * p.wr) filter (where o.is_proj_top_n)
            / nullif(sum(o.projected_share) filter (where o.is_proj_top_n), 0)    as ev_proj_top6,
        sqrt(
            sum(o.projected_share * o.projected_share * p.wr_var) filter (where o.is_proj_top_n)
            / nullif(sum(o.projected_share) filter (where o.is_proj_top_n), 0) ^ 2
        )                                                                         as ev_proj_top6_se
    from pairs as p
    join projected as o on o.archetype = p.opponent
    group by p.archetype
),

scored as (
    select
        r.*,
        e.ev_field,
        e.ev_top6,
        e.ev_top6_se,
        e.ev_top6 - p.confidence_z * e.ev_top6_se                  as ev_top6_lb,
        e.ev_top6 + p.confidence_z * e.ev_top6_se                  as ev_top6_ub,
        ep.ev_proj_top6,
        ep.ev_proj_top6 - p.confidence_z * ep.ev_proj_top6_se      as ev_proj_top6_lb,
        e.coverage,
        e.coverage_top6,
        e.matches_observed,
        pr.projected_share,
        h.peak_share,
        h.peak_month,
        not r.is_top_n
            and r.archetype <> 'Unknown'
            and coalesce(e.coverage_top6, 0) >= p.sleeper_min_coverage
            and (
                (e.ev_top6 >= p.sleeper_min_ev
                    and e.ev_top6 - p.confidence_z * e.ev_top6_se > p.sleeper_min_lb)
                or (ep.ev_proj_top6 >= p.sleeper_min_ev
                    and ep.ev_proj_top6 - p.confidence_z * ep.ev_proj_top6_se > p.sleeper_min_lb)
            )                                                       as is_positioned
    from ranked as r
    join ev as e using (archetype)
    join ev_proj as ep using (archetype)
    join projected as pr using (archetype)
    left join history as h using (archetype)
    cross join params as p
),

labelled as (
    select
        s.*,
        case
            when not s.is_positioned then null
            when coalesce(s.peak_share, 0) >= p.faded_peak_min and s.share < p.faded_now_max
                then 'faded & positioned'
            -- share_prior is null when the field has no prior-period data at all: no trend then
            when s.share < p.rising_max_share
                and s.share_prior is not null
                and (s.share_recent / nullif(s.share_prior, 0) >= p.rising_min_growth
                     or (s.share_prior = 0 and s.share_recent > 0))
                then 'rising'
            when s.share < p.rare_max_share
                then 'rare & strong'
        end as sleeper_label
    from scored as s
    cross join params as p
)

select
    archetype,
    decks,
    share,
    share_unweighted,                                    -- plain deck count share (D19)
    banned_card_pct,         -- share of its decks that ran a now-banned card: results may flatter it
    ev_field,
    ev_top6,
    ev_top6_se,
    ev_top6_lb,
    ev_top6_ub,
    projected_share,
    projected_share - share                              as share_delta,
    coverage,
    coverage_top6,
    matches_observed,
    is_top_n,
    ev_top6 - 0.5                                        as sleeper_score,
    sleeper_label is not null                            as is_sleeper,
    '{{ var('field_platform', 'paper') }}'               as field_platform, -- which field (D17)
    {{ var('post_ban_field', 1) }} = 1                     as post_ban_field, -- dead archetypes removed (D20)
    -- D21 additions
    sleeper_label,
    ev_proj_top6,
    ev_proj_top6_lb,
    share_recent,
    share_prior,
    share_recent / nullif(share_prior, 0)                as share_growth,
    peak_share,
    peak_month,
    -- D25: 'likely' = archetype name inferred from card profiles, not yet confirmed by the owner;
    -- NULL for Unknown
    s.name_status
from labelled
left join {{ ref('int_archetype_status') }} as s using (archetype)
order by is_sleeper desc, sleeper_score desc, share desc
