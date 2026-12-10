-- Finish-based meta metrics per week and per month (D28).
-- Grain: 1 row per (period_grain, period_start, platform, archetype); period_grain in ('week',
-- 'month'), platform in ('mtgo', 'paper'). Last {{ var('history_window_days', 365) }} days,
-- anchored on the latest tournament. Only scoring results (int_deck_points.points > 0) count.
--
-- population  = scoring results;  share = population / all scoring results in the period
-- power       = sum of points;    avg_points = power / population
-- baseline    = all power / all population in the period (every archetype, Unknown included)
-- outperform  = avg_points - baseline: high avg_points on low population is the sleeper signal
-- pop_tier / power_tier (Unknown gets none): over archetypes with population (power) at or above
--   the period's mean, take mean m and sample SD s; 1 if > m + 2s, 2 if > m + s, 3 if >= m.
with bounds as (
    select max(start_at) - to_days({{ var('history_window_days', 365) }}) as window_start
    from {{ ref('int_tournaments') }}
),

scored as (
    select p.*
    from {{ ref('int_deck_points') }} as p
    cross join bounds as b
    where p.points > 0 and p.start_at >= b.window_start
),

periods as (
    select 'week' as period_grain, cast(date_trunc('week', start_at) as date) as period_start,
           platform, archetype, points
    from scored
    union all
    select 'month', cast(date_trunc('month', start_at) as date), platform, archetype, points
    from scored
),

per_archetype as (
    select period_grain, period_start, platform, archetype,
           count(*) as population, sum(points) as power
    from periods
    group by all
),

totals as (
    select
        *,
        sum(population) over w                  as total_population,
        sum(power) over w                       as total_power
    from per_archetype
    window w as (partition by period_grain, period_start, platform)
),

-- tier cut-offs from named archetypes only
means as (
    select period_grain, period_start, platform,
           avg(population) as pop_mean_all, avg(power) as power_mean_all
    from per_archetype
    where archetype <> 'Unknown'
    group by all
),

pop_stats as (
    select a.period_grain, a.period_start, a.platform,
           avg(a.population) as m, coalesce(stddev_samp(a.population), 0) as s
    from per_archetype as a
    join means as x using (period_grain, period_start, platform)
    where a.archetype <> 'Unknown' and a.population >= x.pop_mean_all
    group by all
),

power_stats as (
    select a.period_grain, a.period_start, a.platform,
           avg(a.power) as m, coalesce(stddev_samp(a.power), 0) as s
    from per_archetype as a
    join means as x using (period_grain, period_start, platform)
    where a.archetype <> 'Unknown' and a.power >= x.power_mean_all
    group by all
)

select
    t.period_grain,
    t.period_start,
    t.platform,
    t.archetype,
    cast(t.population as bigint)                        as population,
    t.population / t.total_population                   as share,
    cast(t.power as bigint)                             as power,
    t.power / t.population                              as avg_points,
    t.total_power / t.total_population                  as baseline,
    t.power / t.population - t.total_power / t.total_population as outperform,
    case
        when t.archetype = 'Unknown' then null
        when t.population > ps.m + 2 * ps.s then 1
        when t.population > ps.m + ps.s then 2
        when t.population >= ps.m then 3
    end                                                 as pop_tier,
    case
        when t.archetype = 'Unknown' then null
        when t.power > ws.m + 2 * ws.s then 1
        when t.power > ws.m + ws.s then 2
        when t.power >= ws.m then 3
    end                                                 as power_tier,
    cast(t.total_population as bigint)                  as period_population
from totals as t
left join pop_stats as ps using (period_grain, period_start, platform)
left join power_stats as ws using (period_grain, period_start, platform)
