-- int_matches (all sources) enriched with both players' archetypes.
-- Only matches where BOTH decks are public (and therefore classified) survive the inner joins.
select
    m.tournament_id,
    t.source,
    t.platform,
    t.start_at,
    m.round_label,
    m.is_top_cut,
    m.player_key,
    me.archetype   as archetype,
    m.opponent_key,
    opp.archetype  as opponent_archetype,
    m.result
from {{ ref('int_matches') }} as m
join {{ ref('int_tournaments') }} as t using (tournament_id)
join {{ ref('int_deck_archetypes') }} as me
  on me.tournament_id = m.tournament_id and me.player_key = m.player_key
join {{ ref('int_deck_archetypes') }} as opp
  on opp.tournament_id = m.tournament_id and opp.player_key = m.opponent_key
