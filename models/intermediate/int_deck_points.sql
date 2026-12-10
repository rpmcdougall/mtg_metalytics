-- One row per public deck: the finish points it earns (D28).
--
-- MTGO Challenge-style events (anything but League / Preliminary):
--     Top 8 = 3, Top 16 = 2, Top 32 = 1; +1 for 200+ players, +2 for 400+.
--     The cache publishes a Challenge's top 32 only, so player_count is 32 and the bonus is 0.
-- MTGO Preliminary: 3 / 4 / 5+ wins = 1 / 2 / 3.
-- MTGO League 5-0s: 0, or 1 each when include_leagues = {{ var('include_leagues', 0) }} is 1
--     (Wizards picks which 5-0 lists get published, which skews share).
-- Paper: Top 8 only, by field size: <= 32 = 1, 33-128 = 2, 129-512 = 3, 512+ = 4; Pro Tour = 5.
-- A deck with no standing scores 0.
with decks as (
    select
        d.tournament_id,
        d.player_key,
        d.archetype,
        d.platform,
        d.event_type,
        d.start_at,
        d.standing,
        s.wins,
        t.player_count,
        t.tournament_name ilike '%pro tour%' as is_pro_tour
    from {{ ref('int_deck_archetypes') }} as d
    join {{ ref('int_standings') }} as s using (tournament_id, player_key)
    join {{ ref('int_tournaments') }} as t using (tournament_id)
),

scored as (
    select
        *,
        case
            when platform = 'mtgo' and event_type = 'league'
                then case when {{ var('include_leagues', 0) }} = 1 then 1 else 0 end
            when platform = 'mtgo' and event_type = 'preliminary'
                then case when wins >= 5 then 3 when wins = 4 then 2 when wins = 3 then 1 else 0 end
            when standing is null then 0
            when platform = 'mtgo'
                then case
                    when standing > 32 then 0
                    else (case when standing <= 8 then 3 when standing <= 16 then 2 else 1 end)
                        + (case when player_count >= 400 then 2 when player_count >= 200 then 1 else 0 end)
                end
            when standing > 8 then 0
            when is_pro_tour then 5
            when player_count <= 32 then 1
            when player_count <= 128 then 2
            when player_count <= 512 then 3
            else 4
        end as points
    from decks
)

select
    tournament_id,
    player_key,
    archetype,
    platform,
    event_type,
    start_at,
    standing,
    wins,
    player_count,
    is_pro_tour,
    cast(points as integer) as points
from scored
