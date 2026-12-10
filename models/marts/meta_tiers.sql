-- Composite tier per archetype per week and per month (D28).
-- Grain: 1 row per (period_grain, period_start, archetype) for every named archetype with a
-- scoring result on either platform in the period (Unknown excluded).
-- composite_tier = mean of the MTGO population, MTGO power, paper population and paper power
-- tiers from meta_power, a missing tier (untiered, or absent on that platform) counting as 4.
-- Lower is better: 1.0 means tier 1 everywhere.
with tiers as (
    select
        period_grain,
        period_start,
        archetype,
        max(case when platform = 'mtgo' then pop_tier end)     as mtgo_pop_tier,
        max(case when platform = 'mtgo' then power_tier end)   as mtgo_power_tier,
        max(case when platform = 'paper' then pop_tier end)    as paper_pop_tier,
        max(case when platform = 'paper' then power_tier end)  as paper_power_tier
    from {{ ref('meta_power') }}
    where archetype <> 'Unknown'
    group by all
)

select
    *,
    (coalesce(mtgo_pop_tier, 4) + coalesce(mtgo_power_tier, 4)
        + coalesce(paper_pop_tier, 4) + coalesce(paper_power_tier, 4)) / 4.0 as composite_tier
from tiers
