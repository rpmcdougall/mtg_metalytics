-- One row per external meta report (D29): a Karol weekly breakdown post, later QS monthly updates.
-- window_start / window_end: the ISO week (Mon..Sun) the report describes.
select
    report_id,
    source,
    url,
    title,
    published_at,
    window_start,
    window_end,
    fetched_at
from {{ source('raw', 'ext_report') }}
