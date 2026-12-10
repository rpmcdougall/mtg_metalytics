-- One row per external report / deck with a share (D29): the report's share of MTGO Challenge
-- Top 32 lists vs ours for the same ISO week, through seeds/deck_alias.csv.
--
-- ours: public decks from MTGO Challenges that week with standing <= 32, Unknown included in
--     the total (the report's denominator is every Top 32 list too). A report deck that maps to
--     several of our archetypes (Karol's Tron) gets their summed share.
-- gap_pts = our_share - ext_share, in percentage points. Karol rounds shares to whole percents,
--     so gaps under ~1 point are noise. is_flagged when |gap| > ext_gap_flag_pts: usually our
--     rules split or merge a deck differently (clustering QA), sometimes missing events.
-- is_mapped false: the deck isn't in the alias seed, or is listed with no archetype of ours.
with ext as (
    select report_id, source, window_start, window_end, source_deck, deck_family, value as ext_share
    from {{ ref('stg_ext__deck_stats') }}
    where metric = 'share' and deck_level = 'deck' and window_start is not null
),

alias as (
    select source, source_deck, archetype, match
    from {{ ref('deck_alias') }}
    where archetype is not null
),

our_lists as (
    select archetype, start_at::date as day
    from {{ ref('int_deck_points') }}
    where platform = 'mtgo' and event_type = 'challenge' and standing <= 32
),

weeks as (
    select distinct window_start, window_end from ext
),

week_totals as (
    select w.window_start, count(o.day) as week_lists
    from weeks as w
    left join our_lists as o on o.day between w.window_start and w.window_end
    group by 1
),

week_archetypes as (
    select w.window_start, o.archetype, count(*) as lists
    from weeks as w
    join our_lists as o on o.day between w.window_start and w.window_end
    group by 1, 2
),

mapped as (
    select
        e.report_id,
        e.source_deck,
        string_agg(a.archetype, ' + ' order by a.archetype)                   as archetypes,
        case when bool_and(a.match = 'exact') then 'exact' else 'approx' end  as match,
        coalesce(sum(wa.lists), 0)                                            as our_lists
    from ext as e
    join alias as a on a.source = e.source and a.source_deck = e.source_deck
    left join week_archetypes as wa
        on wa.window_start = e.window_start and wa.archetype = a.archetype
    group by 1, 2
)

select
    e.source,
    e.report_id,
    e.window_start,
    e.window_end,
    e.source_deck,
    e.deck_family,
    m.archetypes,
    m.match,
    m.archetypes is not null                                    as is_mapped,
    e.ext_share,
    cast(m.our_lists as bigint)                                 as our_lists,
    cast(t.week_lists as bigint)                                as week_lists,
    case when m.archetypes is not null and t.week_lists > 0
        then 100.0 * m.our_lists / t.week_lists end             as our_share,
    case when m.archetypes is not null and t.week_lists > 0
        then 100.0 * m.our_lists / t.week_lists - e.ext_share end as gap_pts,
    coalesce(
        m.archetypes is not null and t.week_lists > 0
        and abs(100.0 * m.our_lists / t.week_lists - e.ext_share)
            > {{ var('ext_gap_flag_pts', 2) }},
        false
    )                                                           as is_flagged
from ext as e
left join mapped as m using (report_id, source_deck)
left join week_totals as t using (window_start)
