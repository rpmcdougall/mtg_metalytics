-- Archetype-vs-archetype results over the last {{ var('window_days', 60) }} days
-- (anchored on the latest tournament in the data, not on today, so rebuilds are reproducible).
--
-- Each match appears once from each side (see stg_topdeck__matches), so the matrix is symmetric:
-- win_rate(A, B) = 1 - win_rate(B, A).
-- Mirrors and 'Unknown' decks are excluded.
--
-- win_rate     = (wins + 0.5 * draws) / matches
-- win_rate_lb  = Wilson score 95% lower bound for win_rate with n = matches (z = 1.96):
--               (p + z^2/2n - z * sqrt(p(1-p)/n + z^2/4n^2)) / (1 + z^2/n)
with bounds as (
    select max(start_at) - to_days({{ var('window_days', 60) }}) as window_start
    from {{ ref('stg_topdeck__tournaments') }}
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
    ) / (1 + 1.96 ^ 2 / matches))           as win_rate_lb
from rates
order by archetype, opponent_archetype
