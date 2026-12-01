-- One row per Modern tournament from the MTGODecklistCache (Jiliac fork).
-- tournament_id is the file's path in the cache ('melee.gg/2026/11/22/<slug>'), so it never
-- collides with TopDeck TIDs. Field names confirmed against real files on 2026-12-01.
--
-- platform:   'mtgo' for mtgo.com files, otherwise 'paper'
-- event_type: MTGO events are typed from their name; everything else is 'paper'.
--             Leagues publish only 5-0 decks (no standings, no rounds), so marts can exclude them.
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

parsed as (
    select
        tournament_id,
        source,
        payload -> 'Tournament' ->> 'Name'                              as tournament_name,
        payload -> 'Tournament' ->> 'Uri'                               as tournament_uri,
        -- Date is '2026-11-28' (MTGO) or '2026-11-22T21:15:00+00:00' (Melee); fall back to the
        -- folder date
        coalesce(
            try_cast(left(payload -> 'Tournament' ->> 'Date', 10) as date), event_date
        )                                                               as event_day,
        coalesce(json_array_length(payload, '$.Standings'), 0)          as n_standings,
        coalesce(json_array_length(payload, '$.Decks'), 0)              as n_decks,
        ingested_at
    from latest
)

select
    tournament_id,
    source,
    case when source like 'mtgo.com%' then 'mtgo' else 'paper' end     as platform,
    case
        when source not like 'mtgo.com%'                  then 'paper'
        when lower(tournament_name) like '%league%'       then 'league'
        when lower(tournament_name) like '%preliminary%'  then 'preliminary'
        when lower(tournament_name) like '%qualifier%'    then 'qualifier'
        when lower(tournament_name) like '%showcase%'     then 'showcase'
        when lower(tournament_name) like '%challenge%'    then 'challenge'
        else 'other'
    end                                                                 as event_type,
    tournament_name,
    tournament_uri,
    cast(event_day as timestamp)                                        as start_at,
    cast(date_trunc('week', event_day) as date)                         as start_week,
    greatest(n_standings, n_decks)                                      as player_count,
    ingested_at
from parsed
