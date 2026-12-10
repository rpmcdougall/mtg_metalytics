-- Finish-based meta metrics per week and per month (D28).
-- Grain: 1 row per (period_grain, period_start, platform, archetype); period_grain in ('week',
-- 'month'), platform in ('mtgo', 'paper'). Last {{ var('history_window_days', 365) }} days,
-- anchored on the latest tournament. Only scoring results (int_deck_points.points > 0) count.
--
-- population  = scoring results;  share = population / all scoring results in the period
-- power       = sum of points;    avg_points = power / population
-- baseline    = all power / all population in the period (every archetype, Unknown included)
-- outperform  = avg_points - baseline: high avg_points on low population is the sleeper signal
-- pop_tier / power_tier (Unknown gets none): Quiet Speculation's whole-number SD tiers over all
--   named archetypes in the period and platform; see the cutoffs CTE.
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

-- tier cut-offs (Quiet Speculation's method): mean and sample SD over all named archetypes,
-- each rounded to a whole number, up unless the decimal is below .20 (12.37 -> 13, 12.1 -> 12)
stats as (
    select
        period_grain,
        period_start,
        platform,
        avg(population)                             as pop_mean,
        coalesce(stddev_samp(population), 0)        as pop_sd,
        avg(power)                                  as power_mean,
        coalesce(stddev_samp(power), 0)             as power_sd
    from per_archetype
    where archetype <> 'Unknown'
    group by all
),

cutoffs as (
    select
        period_grain,
        period_start,
        platform,
        case when pop_mean - floor(pop_mean) < 0.2 then floor(pop_mean)
             else floor(pop_mean) + 1 end           as pop_start,
        case when pop_sd - floor(pop_sd) < 0.2 then floor(pop_sd)
             else floor(pop_sd) + 1 end             as pop_step,
        case when power_mean - floor(power_mean) < 0.2 then floor(power_mean)
             else floor(power_mean) + 1 end         as power_start,
        case when power_sd - floor(power_sd) < 0.2 then floor(power_sd)
             else floor(power_sd) + 1 end           as power_step
    from stats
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
    -- tier 3: start..start+step; tier 2: the next step; tier 1: from start + 2*step + 2
    case
        when t.archetype = 'Unknown' then null
        when t.population >= c.pop_start + 2 * c.pop_step + 2 then 1
        when t.population >= c.pop_start + c.pop_step + 1 then 2
        when t.population >= c.pop_start then 3
    end                                                 as pop_tier,
    case
        when t.archetype = 'Unknown' then null
        when t.power >= c.power_start + 2 * c.power_step + 2 then 1
        when t.power >= c.power_start + c.power_step + 1 then 2
        when t.power >= c.power_start then 3
    end                                                 as power_tier,
    cast(t.total_population as bigint)                  as period_population
from totals as t
left join cutoffs as c using (period_grain, period_start, platform)
