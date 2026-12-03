-- One row per player per match (mirrored, same grain as stg_topdeck__matches).
-- Matches look like {"Player1": "A", "Player2": "B", "Result": "2-1-0"}: games won by Player1,
-- games won by Player2, drawn games. Player2 '-' (or empty) is a bye, and '0-0-0' an unreported
-- table; both are dropped. Pairings listed twice (once per player) are kept once.
-- Player1 is normally the winner; equal game wins mean a drawn match.
-- MTGO files only contain the top-8 bracket; Melee and other paper files have every round.
with latest as (
    select *
    from {{ source('raw', 'cache_tournaments') }}
    qualify row_number() over (partition by tournament_id order by ingested_at desc) = 1
),

rounds as (
    select
        tournament_id,
        unnest(cast(payload -> 'Rounds' as json[]))                 as r,
        generate_subscripts(cast(payload -> 'Rounds' as json[]), 1) as round_idx
    from latest
),

matches as (
    select
        tournament_id,
        round_idx,
        r ->> 'RoundName'                                           as round_label,
        unnest(cast(r -> 'Matches' as json[]))                      as m,
        generate_subscripts(cast(r -> 'Matches' as json[]), 1)      as match_idx
    from rounds
),

deduped as (
    -- Melee files list some pairings twice, once from each player's side: nearly every drawn
    -- match (no winner to put first) plus a few decided ones, always with consistent results.
    -- Keep the first listing of each pairing per round (D24 step C), or draws count double.
    -- Byes and unreported tables ('0-0-0', no games played) go first, as in stg_topdeck__matches;
    -- that also drops the '0-0-0' half of a pairing listed once as '0-2-0' and once as '0-0-0'.
    select *
    from matches
    where coalesce(m ->> 'Player2', '') not in ('', '-')
      and (m ->> 'Result') is not null
      and (m ->> 'Result') <> '0-0-0'
    qualify row_number() over (
        partition by tournament_id, round_idx,
                     least(m ->> 'Player1', m ->> 'Player2'),
                     greatest(m ->> 'Player1', m ->> 'Player2')
        order by match_idx
    ) = 1
),

parsed as (
    select
        tournament_id,
        round_label,
        try_cast(regexp_extract(round_label, '^Round (\d+)$', 1) as integer)   as round_number,
        m ->> 'Player1'                                                         as p1,
        m ->> 'Player2'                                                         as p2,
        try_cast(split_part(m ->> 'Result', '-', 1) as integer)                 as p1_games,
        try_cast(split_part(m ->> 'Result', '-', 2) as integer)                 as p2_games
    from deduped
),

seats as (
    select tournament_id, round_label, round_number,
           p1 as player_key, p2 as opponent_key, p1_games as my_games, p2_games as their_games
    from parsed
    union all
    select tournament_id, round_label, round_number,
           p2 as player_key, p1 as opponent_key, p2_games as my_games, p1_games as their_games
    from parsed
)

select
    tournament_id,
    round_label,
    round_number,
    round_number is null                       as is_top_cut,   -- Quarterfinals/Semifinals/Finals
    player_key,
    player_key                                 as player_name,
    opponent_key,
    opponent_key                               as opponent_name,
    case
        when my_games > their_games then 'W'
        when my_games < their_games then 'L'
        else 'D'
    end                                        as result
from seats
where my_games is not null and their_games is not null
  -- drop games involving an ambiguous name: they can't be attributed (D24 step C)
  and not exists (
      select 1 from {{ ref('stg_decklistcache__ambiguous_players') }} as a
      where a.tournament_id = seats.tournament_id
        and a.player_name in (seats.player_key, seats.opponent_key)
  )
