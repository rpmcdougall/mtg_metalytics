-- One row per card play-rate change an external report lists for a deck (D29).
-- pct_from / pct_to: share of that deck's lists playing the card (0-100), over the report's own
-- comparison period (usually last month vs this month). board: 'main' | 'side' | null.
select
    c.report_id,
    r.source,
    r.window_start,
    r.window_end,
    c.source_deck,
    c.card,
    {{ card_key("replace(c.card, '’', '''')") }} as card_key,  -- reports use curly apostrophes
    c.board,
    c.pct_from,
    c.pct_to,
    c.pct_to - c.pct_from    as pct_change
from {{ source('raw', 'ext_card_change') }} as c
join {{ source('raw', 'ext_report') }} as r using (report_id)
