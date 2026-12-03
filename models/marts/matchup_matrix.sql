-- Archetype-vs-archetype results over the last {{ var('matchup_window_days', 180) }} days
-- (anchored on the latest tournament in the data, not on today, so rebuilds are reproducible).
--
-- Each match appears once from each side (see int_matches), so the matrix is symmetric:
-- win_rate(A, B) = 1 - win_rate(B, A).
-- Mirrors and 'Unknown' decks are excluded.
-- win_rate_shrunk (D22) pulls each rate toward 50% by prior_k pseudo-matches (empirical Bayes by
-- default): thin matchups move a lot, well-sampled ones barely move.
--
-- win_rate     = (wins + 0.5 * draws) / matches
-- win_rate_lb  = Wilson score 95% lower bound for win_rate with n = matches (z = 1.96):
--               (p + z^2/2n - z * sqrt(p(1-p)/n + z^2/4n^2)) / (1 + z^2/n)
with bounds as (
    select max(start_at) - to_days({{ var('matchup_window_days', 180) }}) as window_start
    from {{ ref('int_tournaments') }}
),

results as (
    select archetype, opponent_archetype, result
    from {{ ref('int_archetype_matches') }}, bounds
    where start_at >= bounds.window_start
      and archetype <> opponent_archetype
      and archetype <> 'Unknown'
      and opponent_archetype <> 'Unknown'
),

counts as (
    select
        archetype,
        opponent_archetype,
        count(*) filter (where result = 'W')  as wins,
        count(*) filter (where result = 'L')  as losses,
        count(*) filter (where result = 'D')  as draws,
        count(*)                              as matches
    from results
    group by all
),

rates as (
    select *, (wins + 0.5 * draws) / matches as win_rate
    from counts
),

prior as (
    -- Shrinkage strength k (D22): a Beta(k/2, k/2) prior centred on 50%, i.e. k pseudo-matches.
    -- shrinkage_k > 0: fixed k. shrinkage_k = 0: no shrinkage (D07/D18 behaviour).
    -- shrinkage_k < 0 (default): empirical Bayes. Among pairs with >= 10 matches,
    --   observed spread  E[(p_hat - 0.5)^2] = tau^2 + E[p_hat (1 - p_hat) / n]   (truth + noise)
    --   so tau^2 = observed - noise, and a Beta(k/2, k/2) has variance 1 / (4 (k + 1)) = tau^2,
    --   giving k = 0.25 / tau^2 - 1, clamped to [2, 500]; shrinkage_k_fallback if no pairs qualify.
    select
        case
            when {{ var('shrinkage_k', -1) }} >= 0 then {{ var('shrinkage_k', -1) }}::double
            -- explicit count check: DuckDB's greatest() ignores NULLs, so an empty set would
            -- otherwise turn into tau^2 = 1e-6 and k = 500 instead of the fallback
            when count(*) = 0 then {{ var('shrinkage_k_fallback', 40) }}::double
            else least(500, greatest(2,
                0.25 / greatest(
                    avg((win_rate - 0.5) ^ 2) - avg(win_rate * (1 - win_rate) / matches), 1e-6
                ) - 1
            ))
        end as k
    from rates
    where matches >= 10
),

shrunk as (
    -- posterior Beta(alpha, beta) with draws counted as half a win and half a loss
    select
        r.*,
        p.k,
        r.wins + 0.5 * r.draws + p.k / 2      as alpha,
        r.losses + 0.5 * r.draws + p.k / 2    as beta
    from rates as r
    cross join prior as p
)

select
    archetype,
    opponent_archetype,
    wins,
    losses,
    draws,
    matches,
    win_rate,
    -- greatest(0, ...) absorbs floating-point noise at p = 0 (e.g. -3e-17)
    greatest(0, (
        win_rate + 1.96 ^ 2 / (2 * matches)
        - 1.96 * sqrt(win_rate * (1 - win_rate) / matches + 1.96 ^ 2 / (4 * matches ^ 2))
    ) / (1 + 1.96 ^ 2 / matches))           as win_rate_lb,
    -- D22 shrinkage (k = 0 reproduces the raw rate and its D18 sampling variance)
    k                                       as prior_k,
    alpha / (alpha + beta)                  as win_rate_shrunk,
    case
        when k = 0
            then greatest((wins + 0.25 * draws) / matches - win_rate * win_rate, 0) / matches
        else alpha * beta / ((alpha + beta) ^ 2 * (alpha + beta + 1))
    end                                     as win_rate_shrunk_var
from shrunk
order by archetype, opponent_archetype
