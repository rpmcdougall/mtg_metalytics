-- One row per player per match (each 2-player table produces two mirrored rows).
-- Shape (confirmed 2026-12-01; tables also carry winner_games / loser_games, unused for now):
--   rounds: [{"round": 1 | "Top 8", "tables": [
--       {"table": 3, "players": [{"name": "...", "id": "..."}, ...],
--        "winner": "<name>" | "Draw", "winner_id": "<id>", "status": "Completed"}]}]
-- Byes (1 player) and unfinished tables (no winner) are dropped.
with latest as (
    -- latest landed version per tournament (same rule as stg_topdeck__tournaments)
    select *
    from {{ source('raw', 'tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

rounds as (
    select
        t.tournament_id,
        unnest(cast(t.payload -> 'rounds' as json[])) as r
    from latest as t
),

tables as (
    select
        tournament_id,
        r ->> 'round'                                       as round_label,
        unnest(cast(r -> 'tables' as json[]))               as tbl
    from rounds
),

two_player as (
    select
        tournament_id,
        round_label,
        try_cast(round_label as integer)                    as round_number,  -- null for top cut
        try_cast(tbl ->> 'table' as integer)                as table_number,
        tbl ->> 'winner'                                    as winner_name,
        tbl ->> 'winner_id'                                 as winner_id,
        tbl -> 'players' -> 0                               as p1,
        tbl -> 'players' -> 1                               as p2
    from tables
    where json_array_length(tbl, '$.players') = 2
      and coalesce(tbl ->> 'winner', '') <> ''
),

player_rows as (
    -- emit each match from both seats
    select *, p1 as me, p2 as opp from two_player
    union all
    select *, p2 as me, p1 as opp from two_player
)

select
    tournament_id,
    round_label,
    round_number,
    round_number is null                                    as is_top_cut,
    table_number,
    coalesce(nullif(me ->> 'id', ''), me ->> 'name')        as player_key,
    me ->> 'name'                                           as player_name,
    coalesce(nullif(opp ->> 'id', ''), opp ->> 'name')      as opponent_key,
    opp ->> 'name'                                          as opponent_name,
    -- parenthesise ->> : in DuckDB 1.5 it binds looser than =
    case
        when lower(winner_name) = 'draw' then 'D'
        when winner_id is not null and winner_id <> '' and winner_id = (me ->> 'id') then 'W'
        when winner_name = (me ->> 'name') then 'W'
        else 'L'
    end                                                     as result
from player_rows
