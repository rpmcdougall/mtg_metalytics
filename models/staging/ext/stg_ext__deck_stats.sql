-- One row per external report / deck / metric (D29).
-- metric: share and share_change are percentage points (13 = 13% of Challenge Top 32 lists);
-- top8, trophies, pilots, events_present, events_total are counts; on_radar = 1 when the report
-- lists the deck "On the Radar". deck_level 'archetype' rows are Karol's families (Aggro, ...).
select
    s.report_id,
    r.source,
    r.window_start,
    r.window_end,
    s.source_deck,
    s.deck_level,
    s.deck_family,
    s.metric,
    s.value
from {{ source('raw', 'ext_deck_stat') }} as s
join {{ source('raw', 'ext_report') }} as r using (report_id)
